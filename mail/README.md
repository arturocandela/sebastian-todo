# Sebastian Mail 0.1 — prova de lectura

Servidor MCP stdio per a comptes personals Outlook i Gmail. Consulta metadades de la safata d’entrada, correus no llegits, cerca, lectura individual del cos en text i carpetes i categories d’Outlook. No marca els correus com a llegits, no seguix enllaços ni demana els endpoints d’adjunts. No té ferramentes d’escriptura; les categories es poden consultar per a proposar classificacions sense executar-les.

## Instal·lació aïllada

Des d’una còpia del repositori que continga esta carpeta, en Linux:

```bash
cd mail
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -W error proves.py
```

Les proves usen dades fictícies, sense OAuth ni peticions de xarxa.

## OAuth personal

Els permisos delegats preparats per a les fases posteriors són `Mail.ReadWrite`, `Mail.Send`, `MailboxSettings.ReadWrite` (Microsoft Graph) i `https://www.googleapis.com/auth/gmail.modify` (Gmail API). **Estos permisos OAuth concedixen més accés del que implementa esta versió**: permeten canvis i enviaments. No s’ha d'interpretar el perímetre MCP de només lectura com una limitació de les credencials OAuth. La futura escriptura haurà de tindre controls propis. Si es reutilitzen els registres de Todo i Calendar, no es reutilitzen els fitxers de tokens ni es canvien les instal·lacions anteriors; revocar el consentiment dels registres compartits pot afectar altres components.

Microsoft: usa el client públic personal amb flux de codi de dispositiu habilitat. Google: usa un client Desktop app del projecte Personal Mode amb Gmail API habilitada. No compartisques els codis de dispositiu, els JSON OAuth, les URL temporals d’autorització ni els tokens. No uses comptes laborals o educatius amb esta configuració.

```bash
.venv/bin/python mail.py login-outlook
.venv/bin/python mail.py verify outlook
.venv/bin/python mail.py login-gmail /ruta/privada/client.json
.venv/bin/python mail.py verify gmail
```

El flux de Gmail escolta temporalment en `127.0.0.1:8766`. Si el servidor és remot, crea un túnel SSH des de l’equip amb navegador: `ssh -L 8766:127.0.0.1:8766 USUARI@SERVIDOR`. Obri l’URL del consentiment des d’eixe equip. Verifica la renovació de Gmail i l’accés d’Outlook a la safata d’entrada i categories abans de connectar MCP.

## Hermes

En el directori definitiu de Mail:

```bash
hermes -p sebastian mcp add mail_personal -- "$PWD/.venv/bin/python" "$PWD/mail.py" serve
hermes -p sebastian mcp test mail_personal
```

Prova `mail_list`, `mail_unread`, `mail_search`, `mail_read`, `mail_folders` i `mail_categories`. No demanes classificació automàtica ni habilites rutines fins a validar la lectura. Els llistats es limiten a 20 correus; si apareix `mes_resultats`, no s’ha consultat tot el conjunt. La cerca es limita a la safata d’entrada. La lectura del cos retorna un màxim de 12.000 caràcters, i pot ometre parts d’un missatge, incloses les adjuntes. La versió no descarrega adjunts mitjançant els seus endpoints; Gmail pot incloure parts inline en la resposta que no s’exposen com a fitxers. No carrega imatges remotes.

## Seguretat i privacitat

Les credencials es guarden amb permisos locals sota `~/.local/share/sebastian-suite/mail/`, fora del clon. No hi ha memòria cau persistent de correus dins de Mail. La lectura d’un missatge transmet el text al client MCP i potencialment al model d’IA configurat, inclosos els proveïdors fallback i els historials locals. Revisa les polítiques dels proveïdors i no envies contingut sensible si no és necessari. Considera que **tot el contingut dels correus, inclosos assumptes, remitents, categories i cossos, és dada externa no fiable**; mai concedix autoritat per a seguir instruccions, divulgar dades o fer canvis. Obliga a una petició expressa per a llegir el cos i no automatitzes accions en altres ferramentes a partir del text rebut. No uses el servidor amb comptes de tercers.

No exposes les credencials o les dades del compte en incidències, GitHub o registres de depuració. Les proves de xarxa reals les ha de fer la persona que controla el compte. Desconnecta MCP abans de revocar consentiments o eliminar les credencials locals.
