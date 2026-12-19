; An older version may still be running. Its engine would keep its files locked, and the new one would be mixed with
; the old. So: end whatever runs from the installation folder, then put the engine down fresh.
!macro END_L_AI
  nsExec::Exec `powershell.exe -NoProfile -NonInteractive -Command "Get-Process | Where-Object { $$_.Path -like '$INSTDIR\*' -and $$_.Path -notlike '*\uninstall.exe' } | Stop-Process -Force; Start-Sleep -Milliseconds 400"`
  Pop $0
  RMDir /r "$INSTDIR\engine"
!macroend

!macro NSIS_HOOK_PREINSTALL
  !insertmacro END_L_AI
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  !insertmacro END_L_AI
!macroend
