// Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
// SPDX-License-Identifier: GPL-3.0-or-later
// See COPYRIGHT and LICENSE for copying terms and the no-warranty notice.
//! Backup encryption built into the app, so backing up and restoring need no separately installed
//! OpenSSL (Windows has none). The format is exactly OpenSSL's
//! `enc -aes-256-cbc -pbkdf2 -iter 600000 -salt`: a "Salted__" header, an 8-byte salt, key and IV
//! from PBKDF2-HMAC-SHA256, PKCS#7 padding. Backups made before stay readable, and
//! `openssl enc -d` can still open new ones by hand.
//!
//! The Python runtime runs `<app> --pm-crypt encrypt|decrypt INPUT OUTPUT [SALT_HEX]` with the
//! passphrase on the first line of stdin, the way `openssl -pass stdin` reads it.

use aes::cipher::{generic_array::GenericArray, BlockDecryptMut, BlockEncryptMut, KeyIvInit};
use std::fs::{File, OpenOptions};
use std::io::{self, BufRead, Read, Write};

pub const ITERATIONS: u32 = 600_000;
const MAGIC: &[u8; 8] = b"Salted__";
const CHUNK: usize = 1 << 16;
const USAGE: &str = "usage: --pm-crypt encrypt|decrypt INPUT OUTPUT [SALT_HEX], passphrase on stdin";

fn derive(password: &[u8], salt: &[u8], iterations: u32) -> ([u8; 32], [u8; 16]) {
    let mut material = [0u8; 48];
    pbkdf2::pbkdf2_hmac::<sha2::Sha256>(password, salt, iterations, &mut material);
    let (mut key, mut iv) = ([0u8; 32], [0u8; 16]);
    key.copy_from_slice(&material[..32]);
    iv.copy_from_slice(&material[32..]);
    (key, iv)
}

fn fill(input: &mut impl Read, buffer: &mut [u8]) -> io::Result<usize> {
    let mut filled = 0;
    while filled < buffer.len() {
        match input.read(&mut buffer[filled..]) {
            Ok(0) => break,
            Ok(read) => filled += read,
            Err(error) if error.kind() == io::ErrorKind::Interrupted => {}
            Err(error) => return Err(error),
        }
    }
    Ok(filled)
}

pub fn encrypt(password: &[u8], salt: [u8; 8], iterations: u32, input: &mut impl Read, output: &mut impl Write) -> io::Result<()> {
    let (key, iv) = derive(password, &salt, iterations);
    let mut cipher = cbc::Encryptor::<aes::Aes256>::new(&key.into(), &iv.into());
    output.write_all(MAGIC)?;
    output.write_all(&salt)?;
    let mut buffer = vec![0u8; CHUNK];
    loop {
        let read = fill(input, &mut buffer)?;
        let end = if read == CHUNK { read } else {
            // PKCS#7: 1 to 16 bytes of the pad length; a whole block when the data is aligned.
            let pad = 16 - read % 16;
            buffer[read..read + pad].fill(pad as u8);
            read + pad
        };
        for block in buffer[..end].chunks_exact_mut(16) {
            cipher.encrypt_block_mut(GenericArray::from_mut_slice(block));
        }
        output.write_all(&buffer[..end])?;
        if read < CHUNK {
            return output.flush();
        }
    }
}

/// Errors use OpenSSL's wording ("bad magic number", "bad decrypt"): the runtime maps them to
/// "Wrong passphrase, or the file is damaged".
pub fn decrypt(password: &[u8], iterations: u32, input: &mut impl Read, output: &mut impl Write) -> Result<(), String> {
    let failed = |error: io::Error| error.to_string();
    let mut header = [0u8; 16];
    if fill(input, &mut header).map_err(failed)? != 16 || &header[..8] != MAGIC {
        return Err("bad magic number".into());
    }
    let (key, iv) = derive(password, &header[8..], iterations);
    let mut cipher = cbc::Decryptor::<aes::Aes256>::new(&key.into(), &iv.into());
    let mut buffer = vec![0u8; CHUNK];
    // The newest block may end in padding, so it is written only once more data follows.
    let mut held: Option<[u8; 16]> = None;
    loop {
        let read = fill(input, &mut buffer).map_err(failed)?;
        if read % 16 != 0 {
            return Err("bad decrypt".into());
        }
        if read > 0 {
            for block in buffer[..read].chunks_exact_mut(16) {
                cipher.decrypt_block_mut(GenericArray::from_mut_slice(block));
            }
            if let Some(previous) = held.take() {
                output.write_all(&previous).map_err(failed)?;
            }
            output.write_all(&buffer[..read - 16]).map_err(failed)?;
            let mut last = [0u8; 16];
            last.copy_from_slice(&buffer[read - 16..read]);
            held = Some(last);
        }
        if read < CHUNK {
            break;
        }
    }
    let last = held.ok_or("bad decrypt")?;
    let pad = last[15] as usize;
    if pad == 0 || pad > 16 || last[16 - pad..].iter().any(|&byte| byte as usize != pad) {
        return Err("bad decrypt".into());
    }
    output.write_all(&last[..16 - pad]).map_err(failed)?;
    output.flush().map_err(failed)
}

fn salt(value: Option<&String>) -> Result<[u8; 8], String> {
    let value = value.ok_or(USAGE)?;
    if value.len() != 16 || !value.bytes().all(|byte| byte.is_ascii_hexdigit()) {
        return Err("The salt must be 16 hexadecimal characters.".into());
    }
    let mut salt = [0u8; 8];
    for (index, byte) in salt.iter_mut().enumerate() {
        *byte = u8::from_str_radix(&value[index * 2..index * 2 + 2], 16).map_err(|_| USAGE)?;
    }
    Ok(salt)
}

fn run(args: &[String]) -> Result<(), String> {
    let [mode, input, output, rest @ ..] = args else { return Err(USAGE.into()) };
    if mode != "encrypt" && mode != "decrypt" {
        return Err(USAGE.into());
    }
    let salt = if mode == "encrypt" { Some(salt(rest.first())?) } else { None };
    let mut password = String::new();
    io::stdin().lock().read_line(&mut password).map_err(|_| "Could not read the passphrase.")?;
    let password = password.trim_end_matches(['\r', '\n']);
    if password.is_empty() {
        return Err("No passphrase was given.".into());
    }
    let mut source = File::open(input).map_err(|error| format!("Could not open the input file: {error}"))?;
    let mut options = OpenOptions::new();
    options.write(true).create(true).truncate(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    let file = options.open(output).map_err(|error| format!("Could not create the output file: {error}"))?;
    let mut target = io::BufWriter::new(file);
    let result = match salt {
        Some(salt) => encrypt(password.as_bytes(), salt, ITERATIONS, &mut source, &mut target).map_err(|error| error.to_string()),
        None => decrypt(password.as_bytes(), ITERATIONS, &mut source, &mut target),
    };
    drop(target);
    if result.is_err() {
        // Never leave partial plaintext or ciphertext behind.
        let _ = std::fs::remove_file(output);
    }
    result
}

/// `Some(exit code)` when the app was started as the backup encryption helper.
pub fn run_from_args() -> Option<i32> {
    let args: Vec<String> = std::env::args().collect();
    if args.get(1).map(String::as_str) != Some("--pm-crypt") {
        return None;
    }
    Some(match run(&args[2..]) {
        Ok(()) => 0,
        Err(message) => {
            eprintln!("{message}");
            1
        }
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    const SALT: [u8; 8] = [1, 2, 3, 4, 5, 6, 7, 8];

    fn sealed(plain: &[u8], iterations: u32) -> Vec<u8> {
        let mut out = Vec::new();
        encrypt(b"correct horse battery", SALT, iterations, &mut &plain[..], &mut out).unwrap();
        out
    }

    #[test]
    fn round_trips_every_padding_and_chunk_boundary() {
        for size in [0, 1, 15, 16, 17, CHUNK - 1, CHUNK, CHUNK + 1, 3 * CHUNK + 5] {
            let plain: Vec<u8> = (0..size).map(|index| (index * 7 % 251) as u8).collect();
            let cipher = sealed(&plain, 1000);
            assert_eq!(cipher.len(), 16 + (size / 16 + 1) * 16, "size {size}");
            let mut opened = Vec::new();
            decrypt(b"correct horse battery", 1000, &mut &cipher[..], &mut opened).unwrap();
            assert_eq!(opened, plain, "size {size}");
        }
    }

    #[test]
    fn matches_openssl_byte_for_byte() {
        // printf 'PostForge backup test vector\n' | openssl enc -aes-256-cbc -pbkdf2 -iter 1000 \
        //   -S 0102030405060708 -pass pass:'correct horse battery' | base64
        let expected = include_bytes!("../test/fixtures/openssl-pbkdf2-1000.bin");
        assert_eq!(sealed(b"PostForge backup test vector\n", 1000), expected);
        let mut opened = Vec::new();
        decrypt(b"correct horse battery", 1000, &mut &expected[..], &mut opened).unwrap();
        assert_eq!(opened, b"PostForge backup test vector\n");
    }

    #[test]
    fn rejects_a_wrong_passphrase_damage_and_other_files() {
        let cipher = sealed(&[42u8; 100], 1000);
        let mut sink = Vec::new();
        assert_eq!(decrypt(b"wrong horse battery", 1000, &mut &cipher[..], &mut sink), Err("bad decrypt".into()));
        assert_eq!(decrypt(b"correct horse battery", 1000, &mut &cipher[..cipher.len() - 3], &mut Vec::new()), Err("bad decrypt".into()));
        assert_eq!(decrypt(b"correct horse battery", 1000, &mut &b"PK\x03\x04 not a backup"[..], &mut Vec::new()), Err("bad magic number".into()));
    }

    #[test]
    fn salt_must_be_sixteen_hex_characters() {
        assert_eq!(salt(Some(&"0102030405060708".to_string())), Ok(SALT));
        assert!(salt(Some(&"0102".to_string())).is_err());
        assert!(salt(Some(&"zz02030405060708".to_string())).is_err());
        assert!(salt(None).is_err());
    }
}
