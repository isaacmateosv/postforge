#!/usr/bin/env python3
# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Rehearse moving this installation to another computer, beside the live one.

Makes a real encrypted backup, installs PostForge into an empty folder, restores the backup there
through the same steps the app uses, and compares both. The copy has its own containers on a network
without Internet access, so it cannot publish, message anyone or touch the live services. Everything
it creates is removed at the end.

    python3 scripts/rehearse_migration.py            backup, install, restore and compare
    python3 scripts/rehearse_migration.py --boot     also start the restored Postiz and query it
                                                     (needs about 850 MB of free Docker memory)
    python3 scripts/rehearse_migration.py --whatsapp move the linked WhatsApp session as well: WhatsApp pauses
                                                     here for about a minute, then resumes on this computer
    python3 scripts/rehearse_migration.py --used     also restore over a copy that already had its own database
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts/lib"))
sys.path.insert(0, str(ROOT / "scripts"))
import pmlib
import postiz_transfer as transfer
import runtime_install
import telegram_settings

PROJECT, PREFIX = "postforge-rehearsal", "pmtest-"
BOOT_MEMORY = 850  # MB
# Settings the restore changes on purpose.
EXPECTED = {"TELEGRAM_ENABLED", "TELEGRAM_MIGRATION_HOLD"}
SHIM = r'''#!%(python)s
# Stands in for `docker` inside the rehearsal: every container name maps to the rehearsal's own, and
# anything that is not one of its containers is refused.
import os, re, subprocess, sys
DOCKER, PROJECT, PREFIX, HOME = %(docker)r, %(project)r, %(prefix)r, %(home)r
NAME = re.compile(r"\bpm-(postgres|redis|temporal|postiz|evolution-api|tunnel)\b")
args = [NAME.sub(PREFIX + r"\1", a) for a in sys.argv[1:]]
args = [a + "-rehearsal" if a == "label=com.docker.compose.project=postforge" else a for a in args]
verb = args[0] if args else ""
def refuse(why):
    sys.stderr.write("rehearsal: refused docker " + verb + ": " + why + "\n"); sys.exit(97)
if verb == "compose":
    if not os.path.realpath(os.getcwd()).startswith(HOME) and HOME not in " ".join(args): refuse("outside the copy")
    os.chdir(HOME)
    os.execv(DOCKER, [DOCKER, "compose", "-p", PROJECT] + args[1:])
if verb == "ps":
    if "label=com.docker.compose.project=" + PROJECT not in args: refuse("unfiltered list")
    done = subprocess.run([DOCKER] + args, capture_output=True, text=True)
    sys.stdout.write(done.stdout.replace(PREFIX, "pm-")); sys.stderr.write(done.stderr); sys.exit(done.returncode)
if verb == "stop":
    for item in args[1:]:
        name = subprocess.run([DOCKER, "inspect", "-f", "{{.Name}}", item], capture_output=True, text=True).stdout.strip()
        if not name.startswith("/" + PREFIX): refuse("not a rehearsal container")
elif verb in ("exec", "inspect", "logs", "start", "restart"):
    if not any(a.startswith(PREFIX) for a in args): refuse("not a rehearsal container")
elif verb not in ("info", "version"): refuse("not part of a restore")
os.execv(DOCKER, [DOCKER] + args)
'''


class Failed(Exception):
    pass


def say(text):
    print(text, flush=True)


def isolate(folder):
    """Give the copy's services their own names, no ports and a network with no way out."""
    path = folder / "docker-compose.yml"
    text = path.read_text()
    text = re.sub(r"(?m)^name: postforge$", "name: " + PROJECT, text)
    text = re.sub(r"(?m)^(    container_name: )pm-", r"\1" + PREFIX, text)
    text = re.sub(r"(?m)^    ports:\n(?:      - .*\n)+", "", text)
    text = re.sub(r"(?m)^    extra_hosts:\n(?:      - .*\n)+", "", text)
    text = re.sub(r"(?m)^    restart: unless-stopped$", '    restart: "no"\n    oom_score_adj: 1000', text)
    text += "\nnetworks:\n  default:\n    internal: true\n"
    left = re.findall(r"(?m)^\s+container_name: (?!%s).*|^    ports:.*" % PREFIX, text)
    if left or text.count("internal: true") != 1 or "name: " + PROJECT not in text:
        raise Failed("The copy could not be isolated: " + "; ".join(left))
    path.write_text(text)


def bridge(folder, environment, operation, payload):
    done = subprocess.run([sys.executable, "-B", str(folder / "scripts/desktop_bridge.py")], cwd=folder, env=environment,
                          input=json.dumps({"operation": operation, "payload": payload}), capture_output=True, text=True, timeout=300)
    try:
        answer = json.loads(done.stdout)
    except ValueError:
        raise Failed(operation + " gave no answer: " + done.stderr[-400:]) from None
    if not answer["ok"]:
        raise Failed(operation + ": " + answer["error"])
    return answer["result"]


def job(folder, environment, payload):
    identifier = bridge(folder, environment, "backup_start", payload)["id"]
    shown = None
    for _ in range(1800):
        state = bridge(folder, environment, "backup_status", {"id": identifier})
        if state.get("stage") != shown:
            shown = state.get("stage")
            say("   " + str(shown).split(" / ")[0])
        if state["state"] == "done":
            return state["result"]
        if state["state"] == "error":
            raise Failed(payload["action"] + ": " + state["error"])
        time.sleep(1)
    raise Failed(payload["action"] + " did not finish")


def tree(folder):
    return {str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(folder.rglob("*")) if path.is_file()} if folder.is_dir() else {}


def tables(docker, container, env):
    """Row counts, plus a digest of the tables that hold the account, channels and posts."""
    def query(sql):
        done = subprocess.run([docker, "exec", container, "psql", "-U", env.get("POSTGRES_USER", "postiz"), "-d",
                               env.get("POSTGRES_DB", "postiz"), "-tA", "-F", "\t", "-v", "ON_ERROR_STOP=1", "-c", sql],
                              capture_output=True, text=True)
        if done.returncode:
            raise Failed("Database check failed: " + done.stderr.strip()[-300:])
        return [line.split("\t") for line in done.stdout.splitlines() if line]
    names = [row[0] for row in query("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1")]
    counts = {name: int(query('SELECT count(*) FROM public."%s"' % name)[0][0]) for name in names}
    digests = {name: query('SELECT coalesce(md5(string_agg(t::text, \'|\' ORDER BY t.id)), \'\') FROM public."%s" t' % name)[0][0]
               for name in ("User", "Organization", "Integration", "Media") if name in names}
    states = dict(query('SELECT state, count(*) FROM public."Post" WHERE "deletedAt" IS NULL GROUP BY 1'))
    return counts, digests, states


def overdue(docker, folder, environment, env):
    """In the copy only: one post an hour late and one for tomorrow, then the step every restore runs."""
    def query(sql):
        done = subprocess.run([docker, "exec", PREFIX + "postgres", "psql", "-U", env.get("POSTGRES_USER", "postiz"), "-d",
                               env.get("POSTGRES_DB", "postiz"), "-qtA", "-v", "ON_ERROR_STOP=1", "-c", sql], capture_output=True, text=True)
        if done.returncode:
            raise Failed("Overdue check failed: " + done.stderr.strip()[-300:])
        return done.stdout.split()
    saved = query('SELECT id FROM public."Post" WHERE "deletedAt" IS NULL ORDER BY id LIMIT 2')
    if len(saved) < 2:
        say("  – fewer than two posts, so the overdue check has nothing to use")
        return True
    query('CREATE TABLE public.rehearsal_posts AS SELECT id, state, "publishDate" FROM public."Post"')
    try:
        for identifier, shift in zip(saved, ("- interval '1 hour'", "+ interval '1 day'")):
            query("UPDATE public.\"Post\" SET state='QUEUE', \"publishDate\"=(now() AT TIME ZONE 'utc') %s WHERE id='%s'" % (shift, identifier))
        code = ("import sys; sys.path.insert(0, 'scripts/lib'); import pmlib, postiz_transfer as t; "
                "e = pmlib.load_env(); print(t.hold_overdue(e), t.scheduled_ahead(e))")
        done = subprocess.run([sys.executable, "-B", "-c", code], cwd=folder, env=environment, capture_output=True, text=True)
        states = [query("SELECT state FROM public.\"Post\" WHERE id='%s'" % identifier)[0] for identifier in saved]
        return done.stdout.split()[:1] == ["1"] and states == ["DRAFT", "QUEUE"]
    finally:
        query('UPDATE public."Post" p SET state=r.state, "publishDate"=r."publishDate" FROM public.rehearsal_posts r WHERE r.id=p.id; DROP TABLE public.rehearsal_posts')


def boot(docker, folder, environment, env):
    """Start the restored Postiz one app at a time, so it fits beside the live services, and prove that a
    scheduled post whose timer stayed on the old computer is picked up here."""
    meminfo = subprocess.run([docker, "exec", "pm-redis", "cat", "/proc/meminfo"], capture_output=True, text=True).stdout
    free = re.search(r"MemAvailable:\s+(\d+)", meminfo)
    if free and int(free[1]) // 1024 < BOOT_MEMORY:
        raise Failed("Starting a second Postiz needs %d MB of free Docker memory and there are %d MB. The live services come "
                     "first: raise Docker's memory limit or stop them during the test." % (BOOT_MEMORY, int(free[1]) // 1024))
    (folder / "boot.yml").write_text('services:\n  postiz:\n    command: ["sleep", "infinity"]\n')
    say("   starting Redis, the scheduler and Postiz's container")
    done = subprocess.run(["docker", "compose", "-f", "docker-compose.yml", "-f", "boot.yml", "--env-file", ".env", "up", "-d", "postiz"],
                          cwd=folder, env=environment, capture_output=True, text=True, timeout=600)
    if done.returncode:
        raise Failed("The restored services did not start: " + done.stderr[-400:])

    def inside(*args, timeout=120):
        return subprocess.run([docker, "exec", PREFIX + "postiz", *args], capture_output=True, text=True, timeout=timeout)

    def query(sql):
        return subprocess.run([docker, "exec", PREFIX + "postgres", "psql", "-U", env.get("POSTGRES_USER", "postiz"), "-d",
                               env.get("POSTGRES_DB", "postiz"), "-qtA", "-c", sql], capture_output=True, text=True).stdout.strip()

    def app(name):
        subprocess.run([docker, "exec", "-d", PREFIX + "postiz", "sh", "-c", "cd /app/apps/%s && exec node --experimental-require-module "
                        "./dist/apps/%s/src/main.js > /tmp/%s.log 2>&1" % (name, name, name)], check=True)

    def workflows():
        return subprocess.run([docker, "exec", PREFIX + "temporal", "sh", "-c", "temporal workflow list --address $(hostname -i):7233 --limit 50"],
                              capture_output=True, text=True).stdout
    patches = inside("sh", "-c", "cd /app && node /pm-patches/preserve-media.js; node /pm-patches/post-location.js; node_modules/.bin/prisma db push "
                     "--schema ./libraries/nestjs-libraries/src/database/prisma/schema.prisma >/tmp/schema.log 2>&1 && echo schema: applied || echo schema: NOT applied", timeout=300)
    patches = [line for line in patches.stdout.splitlines() if "applied" in line]
    app("backend")
    key = query('SELECT "apiKey" FROM public."Organization" WHERE "apiKey" IS NOT NULL LIMIT 1')
    script = ("fetch('http://localhost:3000/public/v1/integrations',{headers:{Authorization:process.argv[1]}})"
              ".then(async r=>console.log(JSON.stringify({status:r.status,channels:r.ok?(await r.json()).length:0})))"
              ".catch(()=>process.exit(1))")
    for _ in range(60):
        done = inside("node", "-e", script, key)
        if done.returncode == 0 and '"status":200' in done.stdout:
            break
        time.sleep(5)
    else:
        raise Failed("The restored Postiz did not answer: " + inside("tail", "-c", "600", "/tmp/backend.log").stdout)
    recovery = any("missingPostWorkflow" in line and "Running" in line for line in workflows().splitlines())
    inside("sh", "-c", "for p in /proc/[0-9]*; do tr '\\0' ' ' < $p/cmdline 2>/dev/null | grep -q 'apps/backend/src/main.js' && kill ${p#/proc/}; done; sleep 3")
    # A post that came due after the restore: its timer exists only on the old computer.
    post = query('SELECT p.id FROM public."Post" p JOIN public."Integration" i ON i.id=p."integrationId" WHERE p."deletedAt" IS NULL AND '
                 'p."parentPostId" IS NULL AND i."deletedAt" IS NULL AND NOT i.disabled AND NOT i."refreshNeeded" LIMIT 1')
    if post:
        query("UPDATE public.\"Post\" SET state='QUEUE', \"publishDate\"=(now() AT TIME ZONE 'utc') - interval '2 minutes' WHERE id='%s'" % post)
    app("orchestrator")
    picked = not post
    for _ in range(48):
        if picked:
            break
        time.sleep(5)
        picked = "post_" + post in workflows()
    if not picked:
        say("   " + inside("tail", "-c", "600", "/tmp/orchestrator.log").stdout)
    return json.loads(done.stdout)["channels"], patches, recovery, picked


def inside(folder, environment, code):
    """Run PostForge's own code in the copy."""
    done = subprocess.run([sys.executable, "-B", "-c", "import sys; sys.path[:0] = ['scripts', 'scripts/lib']; import pmlib, whatsapp_move as w; "
                           "e = pmlib.load_env(); " + code], cwd=folder, env=environment, capture_output=True, text=True, timeout=180)
    if done.returncode:
        raise Failed("The copy failed: " + done.stderr.strip()[-300:])
    return done.stdout.strip()


def whatsapp(docker, folder, environment, env, live, check):
    """The moved session in the copy: complete, loaded by Evolution, and released by parking. The copy has no
    Internet access, so WhatsApp itself never sees two computers."""
    check("the WhatsApp session is identical", json.loads(inside(folder, environment, "import json; print(json.dumps(w._facts(e)))")) == live,
          "%d contacts" % live["contacts"])
    done = subprocess.run(["docker", "compose", "-f", "docker-compose.yml", "--env-file", ".env", "up", "-d", "evolution-api"],
                          cwd=folder, env=environment, capture_output=True, text=True, timeout=300)
    if done.returncode:
        raise Failed("Evolution did not start in the copy: " + done.stderr[-400:])
    script = ("fetch('http://localhost:8080/instance/fetchInstances',{headers:{apikey:process.argv[1]}}).then(async r=>{const b=await r.json();"
              "console.log(JSON.stringify(b.map(i=>[i.id,i.name,!!i.ownerJid])))}).catch(()=>process.exit(1))")

    def loaded():
        for _ in range(60):
            done = subprocess.run([docker, "exec", PREFIX + "evolution-api", "node", "-e", script, env.get("AUTHENTICATION_API_KEY", "")], capture_output=True, text=True)
            if done.returncode == 0:
                return json.loads(done.stdout)
            time.sleep(1)
        raise Failed("Evolution did not answer in the copy")

    def in_use(expected):
        """Whether Evolution holds the session in memory. It loads instances shortly after it starts answering."""
        probe = ("fetch('http://localhost:8080/instance/connectionState/'+process.argv[2],{headers:{apikey:process.argv[1]}})"
                 ".then(async r=>console.log(((await r.json()).instance||{}).state||'none'))")
        for _ in range(15 if expected else 10):
            state = subprocess.run([docker, "exec", PREFIX + "evolution-api", "node", "-e", probe, env.get("AUTHENTICATION_API_KEY", ""),
                                    env.get("WA_INSTANCE", "status-engine")], capture_output=True, text=True).stdout.strip()
            if state not in ("", "none"):
                return True
            time.sleep(1)
        return False
    found = loaded()
    check("Evolution loads the moved session with its phone", found == [[live["instance"], env.get("WA_INSTANCE", "status-engine"), True]] and in_use(True))
    inside(folder, environment, "w._rename_client(e, w.CLIENT, w.PARKED); w._docker('restart')")
    check("a parked session is not used", loaded() == [] and not in_use(False) and inside(folder, environment, "print(bool(w.parked(e)))") == "True")
    inside(folder, environment, "w.unpark(e)")
    check("and can be used again", len(loaded()) == 1 and in_use(True))


def used(docker, folder, environment, env, backup, password, fingerprint, before, check):
    """Restore over a copy whose database was created with another password."""
    other = secrets.token_hex(16)
    done = subprocess.run([docker, "exec", PREFIX + "postgres", "psql", "-U", env["POSTGRES_USER"], "-d", env["POSTGRES_DB"], "-c",
                           "ALTER ROLE \"%s\" PASSWORD '%s'" % (env["POSTGRES_USER"], other)], capture_output=True)
    if done.returncode:
        raise Failed("The copy's database login could not be changed")
    path = folder / ".env"
    path.write_text(path.read_text().replace(env["POSTGRES_PASSWORD"], other))
    job(folder, environment, {"action": "restore", "file": backup, "password": password, "confirmed": True, "fingerprint": fingerprint, "replace": True})
    after = tables(docker, PREFIX + "postgres", env)
    check("restoring over a used installation brings the same data", (before[0], before[1]) == (after[0], after[1]))
    settings = telegram_settings.read_values(path)
    # Over TCP from another container, as Postiz connects: the local socket accepts any password.
    login = subprocess.run([docker, "run", "--rm", "--network", PROJECT + "_default", "--entrypoint", "psql", "postgres:15-alpine",
                            settings["DATABASE_URL"].replace("@pm-postgres", "@postgres").split("?")[0], "-tAc", "SELECT 1"], capture_output=True, text=True)
    check("its database still opens with the restored settings", settings["POSTGRES_PASSWORD"] == other and login.stdout.strip() == "1", login.stderr.strip()[-200:].replace(other, "***"))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0], epilog=__doc__.split("\n", 2)[2],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--boot", action="store_true", help="also start the restored Postiz and query it")
    parser.add_argument("--whatsapp", action="store_true", help="also move the linked WhatsApp session; it pauses here for about a minute")
    parser.add_argument("--used", action="store_true", help="also restore over a copy that already had its own database")
    options = parser.parse_args()
    docker = shutil.which("docker") or "/usr/local/bin/docker"
    env = pmlib.load_env()
    leftovers = subprocess.run([docker, "ps", "-aq", "--filter", "label=com.docker.compose.project=" + PROJECT], capture_output=True, text=True, check=True).stdout.split()
    if leftovers:
        raise Failed("A previous rehearsal left containers. Remove them: docker compose -p %s down" % PROJECT)
    (ROOT / "run").mkdir(mode=0o700, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="migration-rehearsal-", dir=ROOT / "run")).resolve()
    folder, problems = work / "new-computer", []
    environment = {key: value for key, value in os.environ.items() if key in ("HOME", "TMPDIR", "LANG", "USER", "LOGNAME", "PM_DESKTOP_EXE", "DOCKER_HOST", "DOCKER_CONFIG")}
    environment.update(PATH=str(work / "bin") + os.pathsep + os.environ.get("PATH", ""), PYTHONUTF8="1")

    def check(name, good, detail=""):
        say(("  ✓ " if good else "  ✖ ") + name + (": " + detail if detail else ""))
        if not good:
            problems.append(name)
    live_session = None
    try:
        if options.whatsapp:
            import whatsapp_move
            whatsapp_move.check(env)
            live_session = whatsapp_move._facts(env)
        say("1/5 Backing up this installation")
        password = secrets.token_urlsafe(24)
        live = dict(os.environ, PYTHONUTF8="1")
        before = tables(docker, "pm-postgres", env)
        backup = job(ROOT, live, {"action": "export", "folder": str(work), "password": password, "move_whatsapp": options.whatsapp})
        if options.whatsapp:
            check("this computer released WhatsApp", backup["whatsapp_moved"] and whatsapp_move.parked(env) is not None)
            live_session = whatsapp_move._facts(env)  # as copied: Evolution was stopped before the copy
            whatsapp_move.unpark(env)
            say("   WhatsApp is in use on this computer again")
        say("   %.0f MB, verified" % (os.path.getsize(backup["file"]) / 1e6))

        say("2/5 Installing PostForge in an empty folder")
        listed = subprocess.check_output(["git", "ls-files", "-z", "-co", "--exclude-standard"], cwd=ROOT).decode().split("\0") if (ROOT / ".git").exists() \
            else list(json.loads((ROOT / runtime_install.MANIFEST).read_text())["files"]) if (ROOT / runtime_install.MANIFEST).is_file() \
            else [str(path.relative_to(ROOT)) for name in ("scripts", "v2", "patches", "config", "docs/help") for path in (ROOT / name).rglob("*")] + list(runtime_install.ROOT_FILES)
        runtime_install.build(ROOT, work / "runtime", listed)
        runtime_install.apply(work / "runtime", folder)
        isolate(folder)
        (work / "bin").mkdir()
        shim = work / "bin/docker"
        shim.write_text(SHIM % {"python": sys.executable, "docker": docker, "project": PROJECT, "prefix": PREFIX, "home": str(folder)})
        shim.chmod(0o755)

        say("3/5 Inspecting and restoring the backup there")
        found = job(folder, environment, {"action": "inspect", "file": backup["file"], "password": password})
        try:
            job(folder, environment, {"action": "inspect", "file": backup["file"], "password": password + "x"})
            check("a wrong passphrase is refused", False)
        except Failed:
            check("a wrong passphrase is refused", True)
        restored = job(folder, environment, {"action": "restore", "file": backup["file"], "password": password,
                                             "confirmed": True, "fingerprint": found["fingerprint"]})

        say("4/5 Comparing both installations")
        after = tables(docker, PREFIX + "postgres", env)
        check("every table has the same rows", before[0] == after[0], "%d tables, %d rows" % (len(after[0]), sum(after[0].values())))
        check("account, channels and media records are identical", before[1] == after[1], "%s channels" % after[0].get("Integration", 0))
        held = restored.get("posts_held", 0)
        check("posts keep their state", int(after[2].get("QUEUE", 0)) + held == int(before[2].get("QUEUE", 0)),
              "%s scheduled, %s overdue kept as drafts" % (after[2].get("QUEUE", 0), held))
        source, copy = tree(Path(transfer.UPLOADS)), tree(folder / "data/postiz-uploads")
        check("every media file is identical", source == copy, "%d files" % len(copy))
        old, new = telegram_settings.read_values(ROOT / ".env"), telegram_settings.read_values(folder / ".env")
        changed = sorted(key for key in set(old) | set(new) if old.get(key, "") != new.get(key, "") and key not in EXPECTED)
        check("settings and keys arrived", not changed, "%d values" % len(new) if not changed else "different: " + ", ".join(changed))
        check("an overdue post is held and a future one stays scheduled", overdue(docker, folder, environment, env))
        check("saved places arrived", old.get("POST_PLACES") == new.get("POST_PLACES") and old.get("POST_LOCATION_ID") == new.get("POST_LOCATION_ID"))
        if (ROOT / "data/gateway").is_dir():
            check("the protected login arrived", (folder / "data/gateway").is_dir())
        check("settings are private", os.name == "nt" or (folder / ".env").stat().st_mode & 0o777 == 0o600)
        check("Telegram stays paused, so two computers never share the bot", not telegram_settings.active(telegram_settings.configuration(folder)))
        contacts = found.get("whatsapp_contacts", 0)
        if options.whatsapp:
            check("the linked WhatsApp session arrived", found.get("whatsapp_session") and restored.get("whatsapp_session_restored"))
        else:
            check("Status contacts wait for the same phone", not contacts or (folder / "run/wa-audience-carryover.json").is_file() or any((folder / "run").glob("*audience*")), "%d contacts" % contacts)
        import whatsapp_pending
        check("unsent Statuses wait for a new approval", restored.get("statuses_waiting", 0) == len(whatsapp_pending.carry()), str(restored.get("statuses_waiting", 0)))
        try:
            again = job(folder, environment, {"action": "restore", "file": backup["file"], "password": password, "confirmed": True, "fingerprint": found["fingerprint"]})
            check("a second restore asks before replacing data", not again)
        except Failed as error:
            check("a second restore asks before replacing data", "Existing data" in str(error))

        if options.whatsapp:
            whatsapp(docker, folder, environment, env, live_session, check)
        if options.used:
            used(docker, folder, environment, env, backup["file"], password, found["fingerprint"], before, check)

        say("5/5 Starting the restored Postiz" if options.boot else "5/5 Skipped starting the restored Postiz (use --boot)")
        if options.boot:
            channels, patches, recovery, picked = boot(docker, folder, environment, env)
            check("Postiz starts and accepts the restored API key", channels > 0, "%d channels" % channels)
            check("PostForge's Postiz patches and the database schema apply", bool(patches) and not any("NOT" in line for line in patches), "%d" % len(patches))
            check("Postiz's recovery job runs", recovery)
            check("a scheduled post without its old timer is picked up", picked)
        final = tables(docker, "pm-postgres", env)
        check("the live installation is unchanged", final[1] == before[1] and final[0].get("Post") == before[0].get("Post"))
    finally:
        if options.whatsapp and live_session and whatsapp_move.parked(env) is not None:
            whatsapp_move.unpark(env)
        if (folder / "docker-compose.yml").is_file():
            subprocess.run([docker, "compose", "-p", PROJECT, "-f", str(folder / "docker-compose.yml"), "--env-file",
                            str(folder / ".env") if (folder / ".env").is_file() else os.devnull, "down", "-v", "--timeout", "10"], cwd=folder, capture_output=True)
        shutil.rmtree(work, ignore_errors=True)
        if work.exists():
            say("⚠ Delete this folder by hand; it holds private settings: " + str(work))
    if problems:
        raise Failed("Not ready to move: " + "; ".join(problems))
    say("✔ This installation can be restored on another computer." + ("" if options.boot else " Run with --boot to also start it."))


if __name__ == "__main__":
    try:
        main()
    except (Failed, pmlib.PMError, ValueError, subprocess.SubprocessError) as error:
        print("✖ " + str(error), file=sys.stderr)
        sys.exit(1)
