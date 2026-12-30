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

### Projectes i contextos (Todo 0.3)

Les consultes `todo_projects` i `todo_contexts` agrupen les etiquetes `+Projecte` i `@Context` de les tasques pendents. Són de només lectura, inclús si el servidor té activada l’escriptura. Consoliden variants de majúscules i Unicode equivalent sense modificar les línies originals. Una tasca amb diversos projectes o contextos compta en cadascun d’ells; també es compten les tasques sense etiqueta. `+Prova` i `+AlgunDia` apareixen en les consultes; no s’han d’interpretar automàticament com a prioritat o disponibilitat.

`todo_project_summary` rep un nom exacte amb o sense el prefix `+`. Retorna el nombre de pendents, prioritats, terminis vençuts i pròxims, plans i estimacions en minuts. Els camps `due:AAAA-MM-DD`, `plan:AAAA-MM-DD` i `est:2h` o `est:30m` invàlids o repetits es marquen; el temps estimat conegut no inclou les tasques sense estimació vàlida. Si no n’hi ha cap, retorna null en lloc de zero. Les dates es comparen en Europe/Madrid. Les consultes admeten `limit` i `offset`; els totals del resum corresponen al conjunt complet. No es creen fitxers de projectes, ni es requerixen permisos OAuth nous.

Per a una instal·lació privada anterior, no substituïsques `sebastian.py` pel fitxer públic. El mantenidor pot generar una còpia amb l’ampliació mitjançant `scripts/patch-todo-projects.py` i copiar `projectes.py` al mateix directori, després de fer una còpia, comprovar que el pedaç és compatible i executar les proves. El script només escriu el resultat en l’eixida estàndard i rebutja versions incompatibles.

## Google Calendar

**Per a ús exclusivament personal, es recomana [Personal Mode de Google OAuth](https://console.cloud.google.com/auth/overview/personal).** Crea un projecte nou amb el compte que autoritzarà l’aplicació i un client de tipus Desktop app. El mode personal limita l’autorització al compte creador i evita la caducitat especial de set dies de les aplicacions External en proves, sense obligar a verificar la marca. No es pot convertir un projecte External existent a Personal Mode. Consulta la [guia oficial del mode personal](https://support.google.com/cloud/answer/15544987) i la [configuració de públic](https://support.google.com/cloud/answer/15549945).

Activa Calendar API en el projecte i guarda el JSON del client fora del clon, en un directori privat. Si uses un projecte External, revisa l'estat de publicació i les [excepcions de verificació](https://support.google.com/cloud/answer/13464323). No compartisques el client ni els tokens.

Els [permisos de Google](https://developers.google.com/workspace/calendar/api/auth) que sol·licita el programa són:

- `calendar.calendarlist.readonly`: enumerar els calendaris.
- `calendar.events.freebusy`: consultar la disponibilitat.
- `calendar.app.created`: crear calendaris secundaris i gestionar els seus esdeveniments, només quan s’autoritza l’escriptura. No cal concedir accés complet a Calendar.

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

Confirma amb `CREA` per crear el calendari secundari 🦀 Sebastian una sola vegada. Verificar força una renovació actual i comprova la lectura, no l’escriptura. Si cal renovar el consentiment, repetix login-plan. Consultar periòdicament el calendari no allarga un consentiment de prova caducat. El mode personal elimina eixe límit especial, no altres causes de revocació o caducitat.

### Migració des d’un projecte OAuth anterior

No substituïsques les credencials d’una instal·lació que funciona sense preparar una còpia i provar el projecte nou de manera aïllada. Un client d’un altre projecte pot consultar la disponibilitat del calendari antic però no poder-hi escriure amb `calendar.app.created`. Si ocorre, crea un calendari nou amb el client nou i conserva l’antic com a font de disponibilitat (rol opcional sebastian). No amplies els permisos OAuth per a evitar esta limitació.

Pausa el client MCP i les rutines abans de canviar les credencials i la selecció activa. Comprova la renovació, la disponibilitat de tots els calendaris i una reserva de prova amb aprovació humana. Conserva el projecte anterior i les còpies fins que hages verificat la renovació a llarg termini. No publiques les dades de migració.

Copia els fitxers `agenda/*.example.toml` com a `planning.toml` i `calendari_escolar.toml` dins d’agenda per a personalitzar-los. No puges les còpies. Els extrems de les vacances són inclusius. El filtre opcional compara la jornada completa amb un patró setmanal. Una reunió coincident pot quedar oculta. Revisa els intervals omesos abans de reservar. La consulta busy conserva els intervals originals.

## Correu personal (opcional)

Sebastian Mail permet consultar, cercar, classificar i enviar correus d’Outlook personal. Gmail només permet enviar quan es demana explícitament. Els canvis de correu i els enviaments requerixen aprovació humana. Les preferències de classificació es calculen localment a partir de canvis verificats, sense escriptura automàtica.

El component s’instal·la de manera independent de Todo i Calendar. Consulta la [guia de Sebastian Mail](https://github.com/arturocandela/sebastian-todo/tree/main/mail) per a les proves, els permisos OAuth i el registre MCP. No cal instal·lar-lo per a utilitzar les altres ferramentes.

## Hermes Agent

Amb un perfil propi anomenat sebastian, registra els servidors que necessites.

```bash
hermes -p sebastian mcp add todo_onedrive -- "$PWD/todo/.venv/bin/python" "$PWD/todo/sebastian.py" serve
hermes -p sebastian mcp add agenda_google -- "$PWD/agenda/.venv/bin/python" "$PWD/agenda/agenda.py" serve
hermes -p sebastian mcp test agenda_google
```

Usa `calendar_busy` per a veure els intervals i `calendar_free` per a planificar. Prova `calendar_confirm` amb el codi `PROVA` dos vegades, denegant i acceptant. Si la interfície no demana aprovació humana, no habilites la ferramenta per a reserves reals.

`calendar_propose` prepara una proposta durant 24 hores. `calendar_confirm` demana una única aprovació humana MCP i torna a comprovar disponibilitat. No cal una confirmació addicional del model. Una resposta amb estat guardat, aprovacio_humana acceptada i escriptura true acredita que el bloc s’ha guardat; escriptura false indica que no s’ha escrit i null que no es pot confirmar el resultat. També pots executar `agenda/.venv/bin/python agenda/agenda.py` amb `pending`, `approve CODI` o `reject CODI`. Davant una resposta incerta, comprova el calendari abans de repetir. La modificació i la cancel·lació de cites existents es fan en Google Calendar.

## Rutines opcionals

Previsualitza `agenda/.venv/bin/python agenda/resum.py mati`, amb les alternatives `nit` i `setmana`. S’ometen les tasques +Prova. Si no hi ha contingut, el procés no emet cap missatge.

Revisa els horaris de mostra i el perfil abans d’executar `bash hermes/rutines.sh`. Requerix un perfil sebastian amb SOUL.md, Telegram privat configurat i suport de cron amb --no-agent. Fa una còpia del perfil, instal·la instruccions i crea tres rutines després de confirmar el destí. Utilitza rutes absolutes. No mogues el clon després d’instal·lar-les. Comprova `hermes -p sebastian cron list`. Per a desactivar-les, pausa les tres rutines en Hermes. Revisa els marcadors .registered del directori scripts del perfil abans de tornar a instal·lar-les.
