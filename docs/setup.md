# Guia d’instal·lació

Necessites Linux, Bash, Git i [uv](https://docs.astral.sh/uv/). Executa les ordres des de l’arrel del projecte. Els exemples usen Europe/Madrid. Les credencials es creen per a cada instal·lació i es guarden fora del repositori.

## Instal·lació local

```bash
git clone https://github.com/arturocandela/sebastian-todo.git
cd sebastian-todo
bash scripts/install.sh
```

L’instal·lador prepara dos entorns de Python 3.12 i executa les proves amb dades simulades. Pots repetir-les amb `bash scripts/test.sh`. Tria la integració que necessites. Per als resums automàtics necessitaràs les dos.
## OneDrive personal

Registra una aplicació de client públic compatible amb comptes Microsoft personals. Activa el flux de codi de dispositiu i el permís delegat [Files.ReadWrite.AppFolder](https://learn.microsoft.com/graph/onedrive-sharepoint-appfolder). El programa demana l’identificador del client, sense secret d’aplicació.

```bash
todo/.venv/bin/python todo/sebastian.py login
```

Obri la carpeta d’aplicació que indica el programa i crea-hi un fitxer UTF-8 anomenat `todo.txt` de fins a 1 MiB. Comença amb dades de prova.

```bash
todo/.venv/bin/python todo/sebastian.py list --refresh --timing
todo/.venv/bin/python todo/sebastian.py enable-write
# Torna al mode de lectura quan vulgues
todo/.venv/bin/python todo/sebastian.py read-only
```

El control de lectura és local. El permís delegat de Microsoft permet escriure en la carpeta de l’aplicació. Les operacions MCP són `todo_list`, `todo_add`, `todo_update` i `todo_complete`. Edició i finalització requerixen una línia pendent exacta i única. El servidor no mostra una targeta d’aprovació per a cada canvi de Todo.

## Google Calendar

Activa Calendar API en un projecte propi. Configura el públic OAuth i crea un client d’escriptori. Guarda el JSON fora del clon, en un directori privat. Consulta els [permisos de Google](https://developers.google.com/workspace/calendar/api/auth) i la [configuració de públic](https://support.google.com/cloud/answer/15549945).

```bash
chmod 600 "$HOME/calendar-client.json"
agenda/.venv/bin/python agenda/agenda.py login "$HOME/calendar-client.json"
agenda/.venv/bin/python agenda/agenda.py select
agenda/.venv/bin/python agenda/agenda.py busy
```

Obri l’enllaç al mateix equip. El retorn temporal escolta en 127.0.0.1, port 8765. Per a un servidor remot pots redirigir eixe port mitjançant SSH. Selecciona com a personal el calendari principal. La consulta simple admet una selecció parcial. El planificador complet necessita tres calendaris diferents amb els rols personal, familiar i laboral.

Per a activar l’escriptura, afig el permís `calendar.app.created` al mateix client i autoritza el mateix compte.

```bash
agenda/.venv/bin/python agenda/agenda.py login-plan "$HOME/calendar-client.json"
agenda/.venv/bin/python agenda/agenda.py init-plan
agenda/.venv/bin/python agenda/agenda.py verify
agenda/.venv/bin/python agenda/agenda.py free "$(date +%F)" 7
```

Confirma amb `CREA` per crear el calendari secundari una sola vegada. Verificar força una renovació actual i comprova la lectura. Si cal renovar el consentiment, repetix login-plan. Consultar periòdicament el calendari no allarga un consentiment de prova caducat.

Copia els fitxers `agenda/*.example.toml` com a `planning.toml` i `calendari_escolar.toml` dins d’agenda per a personalitzar-los. No puges les còpies. Els extrems de les vacances són inclusius. El filtre opcional compara la jornada completa amb un patró setmanal. Una reunió coincident pot quedar oculta. Revisa els intervals omesos abans de reservar. La consulta busy conserva els intervals originals.

## Hermes Agent

Amb un perfil propi anomenat sebastian, registra els servidors que necessites.

```bash
hermes -p sebastian mcp add todo_onedrive -- "$PWD/todo/.venv/bin/python" "$PWD/todo/sebastian.py" serve
hermes -p sebastian mcp add agenda_google -- "$PWD/agenda/.venv/bin/python" "$PWD/agenda/agenda.py" serve
hermes -p sebastian mcp test agenda_google
```

Usa `calendar_busy` per a veure els intervals i `calendar_free` per a planificar. Prova `calendar_confirm` amb el codi `PROVA` dos vegades, denegant i acceptant. Si la interfície no demana aprovació humana, no habilites la ferramenta per a reserves reals.

`calendar_propose` prepara una proposta durant 24 hores. `calendar_confirm` demana una resposta MCP i torna a comprovar disponibilitat. També pots executar `agenda/.venv/bin/python agenda/agenda.py` amb `pending`, `approve CODI` o `reject CODI`. Davant una resposta incerta, comprova el calendari abans de repetir. La modificació i la cancel·lació de cites existents es fan en Google Calendar.

## Rutines opcionals

Previsualitza `agenda/.venv/bin/python agenda/resum.py mati`, amb les alternatives `nit` i `setmana`. S’ometen les tasques +Prova. Si no hi ha contingut, el procés no emet cap missatge.

Revisa els horaris de mostra i el perfil abans d’executar `bash hermes/rutines.sh`. Requerix un perfil sebastian amb SOUL.md, Telegram privat configurat i suport de cron amb --no-agent. Fa una còpia del perfil, instal·la instruccions i crea tres rutines després de confirmar el destí. Utilitza rutes absolutes. No mogues el clon després d’instal·lar-les. Comprova `hermes -p sebastian cron list`. Per a desactivar-les, pausa les tres rutines en Hermes. Revisa els marcadors .registered del directori scripts del perfil abans de tornar a instal·lar-les.
