"""Static preflight; no Telegram calls, no secret printing."""
from pathlib import Path
import os
import re
import sys
base=Path(__file__).resolve().parent.parent
sys.path.insert(0, str(base))
from dotenv import dotenv_values
p=base/'.env'
print('App directory:',base)
print('.env exists:',p.is_file())
if p.is_file():
    v=dotenv_values(p,encoding='utf-8-sig')
    tok=str(v.get('BOT_TOKEN') or '').strip()
    print('Telegram token syntax plausible:', bool(re.fullmatch(r'\d{5,15}:[A-Za-z0-9_-]{30,}',tok)))
    print('Admin ID set:',str(v.get('PRIMARY_ADMIN_ID') or '').strip().isdigit())
    print('Bot username set:', bool(str(v.get('BOT_USERNAME') or '').strip()))
    print('OpenRouter key set:',bool(str(v.get('OPENROUTER_API_KEY') or '').strip()))
print('Default handwriting font present:',(base/'mera.ttf').is_file())
print('Notebook background image present:',(base/'notebook_grid_left.jpg').is_file())
print('A3 vector frame present:',(base/'assets/a3_landscape_reference.pdf').is_file())
print('Persistent SQLite present:',(base/'data/conspector.sqlite3').is_file())
print('This check does not validate the token against Telegram servers.')
