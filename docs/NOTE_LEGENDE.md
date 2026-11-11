# Legende per risultati benchmark e audit - CLCSA

Questi file TSV sono separati da TAB e possono essere incollati direttamente in Excel.
I codici di colonna e di stato restano in inglese per non rompere script o dashboard già esistenti.
Le spiegazioni sono in italiano. Campi vuoti negli eventi audit significano normalmente
che quell'evento non contiene quel dato; non equivalgono a False o a zero.

Attenzione : benchmark_passed verifica expected_control e final_status, non verifica da solo
l'effettivo numero di retry e repair. Le metriche di correctness, QoS e compliance
vanno analizzate separatamente.

Nota su final_status : STOP_TIMEOUT e STOP_TOKEN_BUDGET sono stop effettuati ai punti
di controllo del grafo, non limiti hard che interrompono una chiamata LLM in corso.

L'audit CSV contiene tutti gli eventi, anche di run precedenti, perché audit.jsonl è cumulativo.
Il CSV audit specifico del benchmark è limitato ai run_id di quella esecuzione.

Novità Runner resiliente : FAILED_LLM e FAILED_RUNTIME segnalano eccezioni
intercettate dal Benchmark Runner (non nuovi nodi LangGraph). I campi
error_type, error_message, error_stage sono sempre presenti nel CSV.
Per un'eccezione, le metriche non disponibili sono lasciate vuote,
non a zero. Il Runner continua dopo errori nell'Agent Path; una Gold SQL
fallita invece interrompe deliberatamente il benchmark per evitare
risultati di riferimento non validi.

Se l'errore avviene prima che il Runtime restituisca AgentState, il
run_id puo' essere assente e gli eventi audit relativi a quel tentativo
non comparire nel CSV audit filtrato per gli ID delle run concluse.
