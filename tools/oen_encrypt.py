"""応援歌の曲データを暗号化して oen.enc を作る（パスワードはリポジトリに入れない）。
使い方: python tools/oen_encrypt.py <曲データ.json> [パスワードのファイル]
  曲データ: ~/antigravity/応援歌/oen_songs.json（[{title,bar,tempo,text}, ...]）
  パスワード: 既定は %USERPROFILE%/.config/trumpet-drill/password.txt
ページ側は WebCrypto（PBKDF2-SHA256 → AES-GCM）で同じ手順で開く。
"""
import sys, os, json, base64, secrets
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

ITER = 250000
src = sys.argv[1]
pwf = sys.argv[2] if len(sys.argv) > 2 else os.path.expanduser('~/.config/trumpet-drill/password.txt')
pw = open(pwf, encoding='utf-8').read().strip()
data = json.dumps(json.load(open(src, encoding='utf-8')), ensure_ascii=False, separators=(',', ':')).encode('utf-8')
salt, iv = secrets.token_bytes(16), secrets.token_bytes(12)
key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITER).derive(pw.encode('utf-8'))
ct = AESGCM(key).encrypt(iv, data, None)
b = lambda x: base64.b64encode(x).decode()
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'oen.enc')
json.dump({'v': 1, 'iter': ITER, 'salt': b(salt), 'iv': b(iv), 'ct': b(ct)}, open(out, 'w', encoding='utf-8'))
print('oen.enc を作りました', len(ct), 'bytes')
