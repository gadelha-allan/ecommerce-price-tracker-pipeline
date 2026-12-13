-- Banco de aplicação do Metabase, separado do warehouse: sem isto o Metabase
-- cria ~200 tabelas internas no schema public do price_tracker.
CREATE DATABASE metabase;
