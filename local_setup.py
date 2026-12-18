"""Optional, interactive setup of a new private local Streamlit secrets file."""
import getpass
import json
import os
from pathlib import Path


def setup():
    folder=Path(__file__).resolve().parent/'.streamlit'
    path=folder/'secrets.toml'
    if path.exists() or (Path.home()/'.streamlit'/'secrets.toml').exists():
        print('Existing Streamlit secrets detected. No settings have been changed.')
        return
    print('You can run sample sessions with both fields empty. Passwords you set are stored locally in .streamlit/secrets.toml.')
    maker=getpass.getpass('Choose a market maker password or press Return for samples only  ')
    if not maker:
        return
    terminal=getpass.getpass('Choose a separate research terminal password  ')
    while not terminal or terminal==maker:
        terminal=getpass.getpass('Enter a nonempty terminal password that differs from the first  ')
    folder.mkdir(exist_ok=True)
    # Exclusive create and owner-only permissions on Unix.
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w',encoding='utf-8') as f:
        for name,value in [('MARKET_MAKER_PASSWORD',maker),('TERMINAL_PASSWORD',terminal)]:
            f.write(name+' = '+json.dumps(value,ensure_ascii=False)+'\n')
    print('Local passwords saved. Keep the secrets file private.')


if __name__=='__main__':
    setup()
