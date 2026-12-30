# Validação no navegador / Browser release check

Instale os navegadores gerenciados pelo Playwright com
pnpm --dir apps/web exec playwright install chromium firefox.
O comando python scripts/check_browsers.py executa duas passagens nos
dois motores com bases distintas e seed de incidente 17. Uma etapa pulada
reprova o conjunto. O vídeo começa depois do login.

Reports under .agentforge/evidence/060 are local and ignored. The failure
trace includes only file, source line, step categories, timing and status.
Raw browser traces are disabled because they may contain session credentials.
