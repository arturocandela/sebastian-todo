# Privacitat de Sebastian Todo

Sebastian Todo és programari d’execució local. Qui l’instal·la configura els comptes, els clients OAuth, les ferramentes i els destinataris. No hi ha un servidor central del projecte que reculla les dades de les instal·lacions.

## Dades i finalitats

| Permís delegat | Finalitat |
|---|---|
| Google Calendar · `calendar.calendarlist.readonly` | Mostrar en la terminal els calendaris disponibles i guardar la selecció local. |
| Google Calendar · `calendar.events.freebusy` | Consultar els intervals d’ocupació i calcular disponibilitat. |
| Google Calendar · `calendar.app.created` | Crear un calendari secundari i escriure-hi blocs confirmats. El permís de Google cobrix els calendaris creats per l’aplicació. El programa fixa un sol identificador de destinació. |
| Microsoft Graph · `Files.ReadWrite.AppFolder` | Llegir i actualitzar todo.txt dins de la carpeta de l’aplicació en OneDrive personal. |

El component opcional Sebastian Mail utilitza permisos delegats separats:

| Permís delegat | Finalitat |
|---|---|
| Microsoft Graph · `Mail.ReadWrite` | Consultar i classificar correus i crear carpetes d’Outlook i traslladar correus a la paperera amb aprovació; no implementa eliminació permanent. |
| Microsoft Graph · `Mail.Send` | Enviar correus d’Outlook després d'aprovació humana. |
| Microsoft Graph · `MailboxSettings.ReadWrite` | Consultar i crear categories globals d’Outlook; no implementa eliminació. |
| Gmail · `gmail.send` | Enviar correus només a petició expressa i amb aprovació humana; no permet lectura de Gmail. |

Els permisos del proveïdor poden ser més amplis que les operacions implementades. La classificació i els enviaments requerixen aprovació humana. No es descarreguen adjunts ni imatges remotes.

La selecció local de calendaris limita les consultes del programa. Els permisos de llista i disponibilitat de Google poden cobrir altres calendaris accessibles. La consulta d’ocupació no demana descripcions, assistents ni ubicacions. Els blocs nous inclouen títol i hores. La identitat del compte pot aparéixer als identificadors locals.

## Destinataris

Les biblioteques OAuth contacten amb Google o Microsoft per a identificar el compte i renovar credencials. Les peticions a Calendar, OneDrive, Outlook i Gmail arriben als proveïdors corresponents. El projecte no incorpora publicitat, analítica ni entrenament de models.

Si connectes un client MCP, les respostes de les ferramentes poden arribar al client i al seu proveïdor d’IA, inclosos títols de tasques, dates, intervals, propostes i, si s’utilitza Mail, metadades i contingut de correus consultats o preparats. La configuració de reserva del client pot canviar el proveïdor. Telegram pot rebre resums, confirmacions i títols quan s’activa la integració. Les rutines locals no invoquen un model. Revisa la retenció de cada servei abans d’activar-lo. No utilitzes dades sensibles en títols.

Mail pot calcular suggeriments de classificació sense un model d’IA addicional; una conversa amb l’assistent pot transmetre les dades de correu al model configurat.

## Conservació, control i eliminació

La instal·lació guarda informació sota `~/.local/share/sebastian-suite/`. La carpeta todo conté la memòria cau de Microsoft, identificadors, una instantània i la còpia anterior a l’última escriptura. La carpeta agenda conté credencials, calendaris seleccionats, destinació i propostes. Les propostes deixen de ser vàlides en 24 hores i es netegen en operacions posteriors. La resta de fitxers persistixen fins que es reemplacen o eliminen. Els permisos locals restringixen l’accés però no xifren el contingut.

La carpeta mail conté credencials, propostes d’enviament i classificació amb caducitat de 30 minuts i historials de canvis i estructura de 30 dies, inclosos resultats incerts. Les dades caducades es netegen en operacions posteriors. La memòria de preferències considera fins a 500 decisions verificades dels últims 180 dies; conté identificadors de remitent i missatge pseudonimitzats amb HMAC, IDs de carpeta, noms de categories, dates i tipus de canvi, sense adreces en clar, assumptes ni cossos. Es neteja físicament quan es registren nous exemples. Es pot reiniciar amb `reset-preferences` sense modificar correus. La memòria no està xifrada i les còpies s’han de protegir com dades privades. Els historials de classificació i les propostes poden contindre dades de correus.

Per a desvincular un compte, pausa les rutines, desconnecta el servidor MCP, revoca el consentiment des de [Google](https://myaccount.google.com/connections) o [Microsoft](https://account.live.com/consent/Manage) i elimina les dades locals corresponents després de revisar les còpies que necessites. Revocar l’accés no esborra els fitxers ni les cites del núvol. Gestiona’ls des del servei d’origen. Revisa també els historials de l’agent, les còpies i els missatges.

Per a consultes generals sobre el codi usa les incidències del repositori sense adjuntar dades personals. Si utilitzes una instal·lació de tercers, consulta la persona responsable del desplegament per a exercir el control de les dades que conserve.

## Sobre esta web

GitHub Pages allotja esta documentació. La web no demana iniciar sessió, no instal·la galetes pròpies ni incorpora analítica. GitHub gestiona les peticions d’allotjament segons la seua [declaració de privacitat](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement).

Per a més informació consulta la [política de dades dels serveis d’API de Google](https://developers.google.com/terms/api-services-user-data-policy) i les [incidències del projecte](https://github.com/arturocandela/sebastian-todo/issues).
