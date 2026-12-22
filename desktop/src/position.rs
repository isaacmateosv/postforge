// Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
// SPDX-License-Identifier: GPL-3.0-or-later
// This computer's position, only when the person presses the button that asks for it. It goes to
// the window and nowhere else; macOS asks for permission the first time.
#[tauri::command]
pub fn position_available()->bool {cfg!(target_os="macos")}

#[cfg(not(target_os="macos"))]
#[tauri::command]
pub async fn current_position()->Result<serde_json::Value,String> {
    Err("This computer's position is available on macOS only. / La posición de este computador solo está disponible en macOS.".into())
}

#[cfg(target_os="macos")]
#[tauri::command]
pub async fn current_position(app:tauri::AppHandle)->Result<serde_json::Value,String> {
    tauri::async_runtime::spawn_blocking(move||mac::locate(&app)).await
        .map_err(|_|"The position request stopped. / La solicitud de posición se detuvo.".to_string())?
}

#[cfg(target_os="macos")]
mod mac {
    use std::{cell::RefCell,sync::mpsc,time::{Duration,Instant}};
    use objc2::rc::Retained;
    use objc2_core_location::{CLAuthorizationStatus,CLLocationManager};

    const DENIED:&str="Allow PostForge Desktop under System Settings → Privacy & Security → Location Services, then try again. / Permite PostForge Desktop en Ajustes del Sistema → Privacidad y seguridad → Localización y vuelve a intentar.";
    const UNKNOWN:&str="This computer's position could not be determined. Check that Wi-Fi is on, then try again. / No se pudo determinar la posición de este computador. Revisa que el Wi-Fi esté encendido y vuelve a intentar.";

    // CLLocationManager belongs to the main thread, so it stays there between polls.
    thread_local!(static MANAGER:RefCell<Option<Retained<CLLocationManager>>> = const {RefCell::new(None)});

    enum Step {Asking,Waiting,Denied,Found(f64,f64,f64)}

    fn on_main<T:Send+'static>(app:&tauri::AppHandle,work:impl FnOnce()->T+Send+'static)->Result<T,String> {
        let (sender,receiver)=mpsc::channel();
        app.run_on_main_thread(move||{let _=sender.send(work());}).map_err(|_|UNKNOWN.to_string())?;
        receiver.recv_timeout(Duration::from_secs(10)).map_err(|_|UNKNOWN.to_string())
    }

    fn poll()->Step {
        MANAGER.with(|slot| {
            let mut slot=slot.borrow_mut();
            let manager=slot.get_or_insert_with(|| unsafe {
                let manager=CLLocationManager::new();
                manager.setDesiredAccuracy(100.0);
                manager.requestWhenInUseAuthorization();
                manager
            });
            let status=unsafe {manager.authorizationStatus()};
            if status==CLAuthorizationStatus::NotDetermined {return Step::Asking;}
            if status==CLAuthorizationStatus::Denied || status==CLAuthorizationStatus::Restricted {return Step::Denied;}
            unsafe {
                manager.startUpdatingLocation();
                if let Some(found)=manager.location() {
                    let (place,accuracy)=(found.coordinate(),found.horizontalAccuracy());
                    // A negative accuracy marks an invalid fix; an old one may be from somewhere else.
                    if accuracy>=0.0 && found.timestamp().timeIntervalSinceNow() > -300.0 {
                        return Step::Found(place.latitude,place.longitude,accuracy);
                    }
                }
            }
            Step::Waiting
        })
    }

    pub fn locate(app:&tauri::AppHandle)->Result<serde_json::Value,String> {
        if !unsafe {CLLocationManager::locationServicesEnabled_class()} {return Err(DENIED.into());}
        // The permission prompt gets time to be read; after that a fix takes a few seconds.
        let mut deadline=Instant::now()+Duration::from_secs(90);
        let mut asking=true;
        let result=loop {
            match on_main(app,poll) {
                Err(error)=>break Err(error),
                Ok(Step::Found(lat,lon,accuracy))=>break Ok(serde_json::json!({"lat":lat,"lon":lon,"accuracy":accuracy})),
                Ok(Step::Denied)=>break Err(DENIED.to_string()),
                Ok(Step::Waiting) if asking=>{asking=false;deadline=Instant::now()+Duration::from_secs(20);}
                Ok(_)=>{}
            }
            if Instant::now()>deadline {break Err(if asking {DENIED} else {UNKNOWN}.to_string());}
            std::thread::sleep(Duration::from_millis(300));
        };
        let _=on_main(app,||MANAGER.with(|slot| {
            if let Some(manager)=slot.borrow_mut().take() {unsafe {manager.stopUpdatingLocation();}}
        }));
        result
    }
}
