# Europastry · Dashboard Meta Ads

Dashboard público de resultados de Meta Ads. Se regenera solo cada día a las 5:00 (hora de Madrid) con los datos hasta ayer.

- `index.html`: el dashboard publicado (GitHub Pages). Se genera, no se edita a mano.
- `template.html`: diseño y lógica del dashboard. Es lo que se edita para cambiar el dashboard.
- `dash_data.json`: datos acumulados desde el 1/1/2026.
- `scripts/update.py`: pide a Windsor los últimos 7 días (o los días que falten), recalcula alcance, valida y regenera `index.html`.
- `.github/workflows/update.yml`: programación diaria. Necesita el secreto `WINDSOR_API_KEY` (Settings → Secrets and variables → Actions).

Si la validación falla (por ejemplo, Windsor aún no tiene los datos de ayer), no se escribe nada: el dashboard sigue con los datos anteriores y el workflow aparece en rojo en la pestaña Actions.
