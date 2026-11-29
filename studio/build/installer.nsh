; Chạy trước khi cài / cập nhật: tắt Việt Hóa Studio đang chạy và backend Python nhúng của nó (resources\python\pythonw.exe
; trong thư mục cài) để không bị khoá file. Không đụng tới Python khác trên máy (kể cả của CircleVault).
!macro customInit
  nsExec::Exec 'taskkill /f /im "VietHoaStudio.exe"'
  Pop $0
  nsExec::Exec `powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Process pythonw,python -ErrorAction SilentlyContinue | Where-Object { $$_.Path -like '$LOCALAPPDATA\Programs\viet-hoa-studio\*' } | Stop-Process -Force"`
  Pop $0
!macroend
