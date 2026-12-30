# Sebastian Todo

[Web del projecte](https://arturocandela.github.io/sebastian-todo/) · [Llicència MIT](LICENSE)

Tres servidors MCP locals per a gestionar un fitxer Todo.txt de OneDrive personal, preparar reserves en Google Calendar i gestionar el correu personal amb Outlook i Gmail. Es poden usar per separat des de la terminal o junts amb un client MCP com Hermes Agent.

**Exemple.** Una tasca com `(B) Revisar el disseny +Demo plan:2030-04-02 due:2030-04-04 est:45m` té una data prevista i un termini diferents. El planificador calcula intervals lliures. Per a reservar un interval cal una proposta i una confirmació.

## Comença amb les proves

En Linux, amb Bash i [uv](https://docs.astral.sh/uv/), executa des de l’arrel del repositori

```bash
bash scripts/install.sh
```

L’instal·lador base prepara dos entorns Python 3.12 i executa les proves amb dades fictícies. No registra comptes, no crea rutines ni necessita credencials. Per a repetir les proves, usa `bash scripts/test.sh`.

| Component | Què fa |
|---|---|
| [todo](todo/) | Llig i actualitza tasques amb Microsoft Graph. Detecta duplicats, comprova canvis de versió i consulta projectes i contextos. |
| [agenda](agenda/) | Consulta ocupació, calcula buits i gestiona propostes d’un sol bloc. |
| [mail](mail/) | Consulta i classifica Outlook, envia correus amb aprovació humana i aprén preferències localment. Gmail només permet l’enviament explícit. Instal·lació opcional i independent. |
| [hermes](hermes/) | Conté instruccions genèriques i tres resums opcionals per Telegram. |
| [Guia](docs/setup.md) | Configuració OAuth, ferramentes MCP i proves de funcionament. |
| [Privacitat](docs/privacy.md) | Dades, permisos, destinataris, retenció i eliminació. |
| [Seguretat](SECURITY.md) | Límits de confiança i incidències. |

Per a instal·lar i provar el component opcional de correu, seguix la [guia de Sebastian Mail](mail/README.md).

## Què cal saber abans de connectar un compte

Cada instal·lació utilitza els seus propis clients OAuth. Per a ús individual es recomana [Personal Mode de Google OAuth](docs/setup.md#google-calendar). Els servidors es comuniquen per entrada i eixida estàndard. L’autorització de Google obri temporalment un receptor local. Les dades d’execució es guarden fora del repositori.

Todo comença en mode de lectura. L’agenda pot crear un calendari secundari dedicat. El planificador treballa amb intervals d’ocupació i no sol·licita el text de les cites existents. No es pot inferir el motiu d’una ocupació a partir de l’horari.

La distribució pública usa configuracions d’exemple, rutes d’estat independents i filtres escolars desactivats per defecte. No s’ha d’instal·lar damunt d’un desplegament privat. El codi del client d’IA, Hermes i els serveis de tercers són dependències externes.

## Web i llicència

GitHub Pages publica la carpeta `docs/` de la branca `main`. El lloc és HTML i CSS estàtic. Si edites la guia, la política de privacitat o la navegació de la portada, executa `python3 scripts/docs.py` amb Pandoc instal·lat i guarda els HTML resultants. La web publicada no necessita Pandoc.

El projecte es distribuïx amb la [llicència MIT](LICENSE).
