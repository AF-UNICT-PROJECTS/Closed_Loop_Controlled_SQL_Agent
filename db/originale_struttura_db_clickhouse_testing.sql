	-- Creazione del database
	CREATE DATABASE IF NOT EXISTS negozio;

	-- 1. Creazione della tabella Prodotti
	CREATE TABLE IF NOT EXISTS negozio.prodotti (
	    id_prodotto UInt32,
	    nome String,
	    quantita_magazzino Int32,
	    prezzo Float32
	) ENGINE = MergeTree()
	PRIMARY KEY id_prodotto
	ORDER BY id_prodotto;

	-- 2. Creazione della tabella Clienti
	CREATE TABLE IF NOT EXISTS negozio.clienti (
	    id_cliente UInt32,
	    nome String,
	    cognome String,
	    email String
	) ENGINE = MergeTree()
	PRIMARY KEY id_cliente
	ORDER BY id_cliente;

	-- 3. Creazione della tabella Ordini (con PK composita e FK logiche)
	CREATE TABLE IF NOT EXISTS negozio.ordini (
	    id_ordine UInt32,
	    id_cliente UInt32,
	    id_prodotto UInt32,
	    quantita_ordinata Int32,
	    data_ordine Date
	) ENGINE = MergeTree()
	PRIMARY KEY (id_ordine, id_prodotto)
	ORDER BY (id_ordine, id_prodotto);

	-- Inserimento dati nella tabella Prodotti
	INSERT INTO negozio.prodotti (id_prodotto, nome, quantita_magazzino, prezzo) VALUES
	(1, 'Monitor 24', 15, 250.00),
	(2, 'Mouse Wireless', 40, 25.50),
	(3, 'Tastiera Meccanica', 20, 60.00),
	(4, 'Webcam HD', 35, 45.00),
	(5, 'Microfono USB', 10, 80.00),
	(6, 'Cuffie Bluetooth', 25, 55.00),
	(7, 'Hard Disk 1TB', 50, 40.00),
	(8, 'SSD 500GB', 30, 65.00),
	(9, 'Router WiFi', 12, 120.00),
	(10, 'Stampante Laser', 8, 150.00);

	-- Inserimento dati nella tabella Clienti
	INSERT INTO negozio.clienti (id_cliente, nome, cognome, email) VALUES
	(1, 'Mario', 'Rossi', 'mario.rossi@email.it'),
	(2, 'Luigi', 'Verdi', 'luigi.verdi@email.it'),
	(3, 'Giulia', 'Bianchi', 'giulia.bianchi@email.it'),
	(4, 'Anna', 'Neri', 'anna.neri@email.it'),
	(5, 'Paolo', 'Gialli', 'paolo.gialli@email.it');

	-- Inserimento dati nella tabella Ordini (Ordini con prodotti multipli)
	INSERT INTO negozio.ordini (id_ordine, id_cliente, id_prodotto, quantita_ordinata, data_ordine) VALUES
	-- Ordine 101 del Cliente 1 (Mario Rossi) contiene 3 prodotti
	(101, 1, 1, 1, '2026-10-01'), 
	(101, 1, 2, 2, '2026-10-01'), 
	(101, 1, 3, 1, '2026-10-01'),

	-- Ordine 102 del Cliente 2 (Luigi Verdi) contiene 2 prodotti
	(102, 2, 6, 1, '2026-10-02'),
	(102, 2, 7, 2, '2026-10-02'),

	-- Ordine 103 del Cliente 3 (Giulia Bianchi) contiene 4 prodotti
	(103, 3, 4, 1, '2026-10-03'),
	(103, 3, 8, 1, '2026-10-03'),
	(103, 3, 9, 1, '2026-10-03'),
	(103, 3, 10, 1, '2026-10-03'),

	-- Ordine 104 del Cliente 4 (Anna Neri) contiene 1 prodotto in grande quantità 
	(104, 4, 1, 5, '2026-10-04');