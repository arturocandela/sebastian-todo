# Seguretat

Mantín els JSON OAuth, les claus, els tokens i els fitxers de tasques fora del clon. Revisa el contingut de cada canvi abans de publicar-lo. Un fitxer ignorat encara es pot afegir de manera forçada. No compartisques enllaços temporals d’autorització ni registres complets.

Els servidors stdio confien en el compte local i en el client MCP. Un client modificat pot respondre a una petició de confirmació. Utilitza només clients de confiança i restringix els usuaris del bot. El bloqueig del fitxer evita concurrència entre processos locals. Una edició externa encara pot coincidir amb una escriptura o una reserva. Conserva còpies i revisa qualsevol resultat incert abans de repetir l’operació.

Si hi ha una exposició, revoca primer les credencials afectades. Per a comunicar una vulnerabilitat utilitza l’opció privada de seguretat de GitHub si està disponible. En cas contrari, demana un canal privat sense publicar dades ni instruccions d’explotació.
