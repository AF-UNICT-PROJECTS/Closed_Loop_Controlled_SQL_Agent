-- Utente usato dall'agente. Defense in depth: anche se l'Harness fallisse,
-- questo account possiede solo SELECT sul database sperimentale.
CREATE USER IF NOT EXISTS agent_reader
IDENTIFIED WITH plaintext_password BY 'agent_reader';

GRANT SELECT ON negozio.* TO agent_reader;
GRANT SELECT ON system.columns TO agent_reader;

-- Ecco nel dettaglio cosa eseguono i comandi :

-- CREATE USER IF NOT EXISTS... : Crea un nuovo utente chiamato agent_reader con password agent_reader(solo se non è già presente nel sistema).

-- GRANT SELECT ON negozio.*... : Concede a questo utente il permesso esclusivo di sola lettura sulle tabelle del database negozio. 
-- L'agente non potrà in alcun modo alterare, inserire o cancellare dati(operazioni di INSERT, UPDATE, DELETE o DROP sono inibite)
-- , fungendo da barriera di sicurezza estrema(defense in depth)qualora la logica di controllo del tuo codice Python dovesse fallire e generare query distruttive.

-- GRANT SELECT ON system.columns... : Fornisce l'accesso in lettura alla tabella interna del sistema contenente i metadati delle colonne.