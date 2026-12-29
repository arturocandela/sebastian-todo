#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
profile="$HOME/.hermes/profiles/sebastian"
base=$(cd ../agenda && pwd -P)
[[ -d "$profile" && -f "$base/resum.py" && -f "$profile/SOUL.md" && ! -L "$profile/SOUL.md" ]] || { echo "Revisa perfil o instal·lació"; exit 1; }
H=(hermes -p sebastian cron)
opts=$("${H[@]}" create --help)
for flag in --no-agent --script --deliver --name; do
  [[ "$opts" == *"$flag"* ]] || { echo "Falta $flag. Revisa hermes -p sebastian cron create --help"; exit 1; }
done
zone=()
if [[ "$opts" == *--timezone* ]]; then zone=(--timezone Europe/Madrid)
else
  echo "Sense --timezone. Comprova que el perfil usa Europe/Madrid."
  read -rp "Escriu MADRID per a continuar. " z
  [[ $z == MADRID ]] || exit 1
fi
read -rp "ID numèric del teu xat PRIVAT de Telegram amb Sebastian (no el token del bot) " id
[[ "$id" =~ ^[1-9][0-9]{3,15}$ ]] || exit 1
echo "Destí telegram:$id. Els resums inclouen horaris i títols de tasques."
read -rp "Per a activar les tres rutines escriu ACTIVA. " ok
[[ $ok == ACTIVA ]] || exit 1
backup=$(mktemp -d "$profile/backup-sebastian-XXXXX")
echo "Còpia a $backup"
cp -p "$profile/SOUL.md" "$backup/"
if ! grep -q '^## Preferències de planificació$' "$profile/SOUL.md"; then
  printf '\n' >> "$profile/SOUL.md"
  cat perfil.md >> "$profile/SOUL.md"
fi
mkdir -p "$profile/skills/sebastian-plan" "$profile/scripts"
skill="$profile/skills/sebastian-plan/SKILL.md"
if test -f "$skill"; then cp -p "$skill" "$backup/"; fi
install -m 600 SKILL.md "$skill"
jobs=$("${H[@]}" list)
create_job(){
  name="seb05-$1"
  file="$profile/scripts/$name.sh"
  if [[ -f $file ]]; then cp -p "$file" "$backup/"; fi
  printf '#!/bin/bash\numask 077\nexec %q %q %q\n' "$base/.venv/bin/python" "$base/resum.py" "$1" > "$file"
  chmod 700 "$file"
  if [[ "$jobs" == *"$name"* || -e "$file.registered" ]]; then echo "$name ja registrat. Revisa el destí en cron list."; return; fi
  "${H[@]}" create "$2" --no-agent --script "$name.sh" --deliver "telegram:$id" --name "$name" "${zone[@]}"
  echo "$id" > "$file.registered"
}
create_job mati '0 8 * * *'
create_job nit '0 20 * * *'
create_job setmana '0 18 * * 0'
"${H[@]}" list
