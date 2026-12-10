# Чистая Windows: установщик с сайта — с кодом (переменная CODE) или против поддельного шлюза; затем повторный запуск.
$ErrorActionPreference = 'Stop'
if ($env:CODE) {
  $env:OPHEL_CODE = $env:CODE
  $out = (Invoke-RestMethod https://ophellabs.space/install.ps1 | Invoke-Expression) 6>&1 | Out-String
  $key = (Get-Content -Raw "$HOME\.omp\agent\ophel-llm.key").Trim()
} else {
  Invoke-RestMethod https://ophellabs.space/install.ps1 | Invoke-Expression
  $key = "ci-$(Get-Random)-key-0000"
  Start-Process python -ArgumentList '-I', 'tests/fake_gateway.py', '18080', $key -NoNewWindow; Start-Sleep 2
  @{ key = $key; url = 'http://127.0.0.1:18080/v1'; level = 'проверка'; default = 'test/fast'; roles = @{}
     models = @(@{ id = 'test/fast'; name = 'fast'; contextWindow = 32000; maxTokens = 4000 }) } | ConvertTo-Json -Depth 4 | Set-Content "$env:TEMP\r.json"
  $env:OPHEL_REDEEM_FILE = "$env:TEMP\r.json"
  $out = (Invoke-RestMethod https://ophellabs.space/install.ps1 | Invoke-Expression) 6>&1 | Out-String
  Remove-Item Env:\OPHEL_REDEEM_FILE
}
Write-Host $out.Replace($key, '***')
if ($out -notmatch 'модель отвечает' -or $out.Contains($key)) { throw 'первый запуск: модель не ответила или ключ попал в вывод' }
$again = (Invoke-RestMethod https://ophellabs.space/install.ps1 | Invoke-Expression) 6>&1 | Out-String
Write-Host $again
if ($again -notmatch 'модели Ophel \(новый код не нужен\) — без изменений') { throw 'повторный запуск: не «без изменений»' }
if ($again -notmatch 'пакет Ophel .* — без изменений') { throw 'повторный запуск: пакет «обновлён» без новой версии' }
