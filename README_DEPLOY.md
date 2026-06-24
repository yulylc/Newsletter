# Newsletter IA — Deploy & configuración (Ubuntu 22.04)

Resumen: script `newsletter.py` busca noticias con Anthropic (web_search), genera resumen y envía email vía Gmail SMTP. Asegúrate de tener las variables en un fichero `.env` en la misma carpeta.

Requisitos en el VPS (Ubuntu 22.04):

- Python 3.10+ (preinstalado en 22.04)
- pip
- Acceso SSH al servidor

Instalación y setup:

1. Clona o copia los archivos al servidor, por ejemplo en `/home/ubuntu/newsletter`.

2. Instala dependencias usando un entorno virtual para evitar el mensaje "externally managed environment":

```bash
sudo apt update
sudo apt install -y python3-pip python3-venv
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

3. Crea `.env` en la misma carpeta con las variables (copia de `.env.example`):

```
ANTHROPIC_API_KEY=sk-anthropic-XXXX
GMAIL_USER=ylopezco84@gmail.com
GMAIL_APP_PASSWORD=XXXXXXXXXXXX
RECIPIENT_EMAIL=ylopezco84@gmail.com
USE_FREE_RSS=1
```

`USE_FREE_RSS=1` activa un modo de prueba gratis que usa fuentes RSS públicas en lugar de Anthropic.

4. Probar localmente:

```bash
cd /home/ubuntu/newsletter
source venv/bin/activate
python newsletter.py
```

Si `ANTHROPIC_API_KEY` no está disponible o no tienes crédito, el script caerá automáticamente a un modo RSS gratuito si `USE_FREE_RSS=1`.

Si todo va bien, el script enviará el correo y registrará en `newsletter.log`.

Configurar cron job (ejecución cada jueves a las 9:00 horario del sistema):

1. Abre el crontab del usuario (por ejemplo `ubuntu`):

```bash
crontab -e
```

2. Añade la siguiente línea (ajusta la ruta si usas otra):

```
0 9 * * 4 cd /home/ubuntu/newsletter && /home/ubuntu/newsletter/venv/bin/python newsletter.py >> /home/ubuntu/newsletter/cron.log 2>&1
```

Explicación: `0 9 * * 4` = minuto 0, hora 9, cualquier día del mes, cualquier mes, jueves (día de la semana 4). El `cd` asegura que `load_dotenv()` cargue el `.env` local.

Gmail App Password (pasos):

1. Entra en tu cuenta Google y habilita la verificación en dos pasos (2FA) si no está habilitada.
2. Ve a `Security` → `App passwords`.
3. Crea una app password para `Mail` y `Other` (por ejemplo `newsletter`).
4. Copia la contraseña generada (16 caracteres) y pégala en `GMAIL_APP_PASSWORD` en `.env`.

Notas de seguridad:

- Guarda `.env` con permisos restringidos: `chmod 600 .env`.
- No subas `.env` a repositorios públicos.

Deploy por SSH (ejemplo con `scp`):

```bash
# desde tu máquina local
scp newsletter.py requirements.txt .env ubuntu@YOUR_VPS_IP:/home/ubuntu/newsletter/
```

O usando `rsync`:

```bash
rsync -avz --progress . ubuntu@YOUR_VPS_IP:/home/ubuntu/newsletter/
```

Solución de problemas:

- Revisa `/home/ubuntu/newsletter/newsletter.log` y `cron.log`.
- Si Anthropic no devuelve resultados, asegúrate de que tu API key tiene permiso para usar web_search tools.
- Para depurar, ejecuta el script manualmente y observa la salida.
