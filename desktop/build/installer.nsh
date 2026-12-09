; Offer Protokol in Windows "Open with" for media files without taking the
; default association away from the user's player.

!macro protokolRegisterExtension EXT
  WriteRegStr SHELL_CONTEXT "Software\Classes\.${EXT}\OpenWithProgids" "Protokol.Media" ""
!macroend

!macro protokolUnregisterExtension EXT
  DeleteRegValue SHELL_CONTEXT "Software\Classes\.${EXT}\OpenWithProgids" "Protokol.Media"
!macroend

!macro protokolEachExtension ACTION
  !insertmacro ${ACTION} "wav"
  !insertmacro ${ACTION} "mp3"
  !insertmacro ${ACTION} "m4a"
  !insertmacro ${ACTION} "ogg"
  !insertmacro ${ACTION} "flac"
  !insertmacro ${ACTION} "aac"
  !insertmacro ${ACTION} "webm"
  !insertmacro ${ACTION} "mp4"
  !insertmacro ${ACTION} "mov"
  !insertmacro ${ACTION} "mkv"
!macroend

!macro customInstall
  WriteRegStr SHELL_CONTEXT "Software\Classes\Protokol.Media" "" "Audio or video (Protokol)"
  WriteRegStr SHELL_CONTEXT "Software\Classes\Protokol.Media\DefaultIcon" "" "$INSTDIR\${APP_EXECUTABLE_FILENAME},0"
  WriteRegStr SHELL_CONTEXT "Software\Classes\Protokol.Media\shell\open" "" "Transcribe with Protokol"
  WriteRegStr SHELL_CONTEXT "Software\Classes\Protokol.Media\shell\open\command" "" '"$INSTDIR\${APP_EXECUTABLE_FILENAME}" "%1"'
  !insertmacro protokolEachExtension protokolRegisterExtension
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
!macroend

!macro customUnInstall
  !insertmacro protokolEachExtension protokolUnregisterExtension
  DeleteRegKey SHELL_CONTEXT "Software\Classes\Protokol.Media"
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
!macroend
