import csv
import datetime
import io
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

import flightPlan


class FlightHoursTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = os.path.join(self.temp_dir.name, 'missoes.db')
        self.original_db_path = flightPlan.db_path
        flightPlan.db_path = lambda: self.database_path
        self.database = None

    def tearDown(self):
        if self.database is not None:
            self.database.bd.close()
        flightPlan.db_path = self.original_db_path
        self.temp_dir.cleanup()

    def test_existing_database_is_migrated_and_block_is_persisted(self):
        connection = sqlite3.connect(self.database_path)
        connection.execute('''CREATE TABLE voos(
            IDVOO integer PRIMARY KEY AUTOINCREMENT,
            ad_de_partida text, ad_de_chegada text,
            nivel_de_voo integer, radial_rumo integer,
            altitude_de_transicao integer, nivel_de_transicao integer,
            mea integer, msa integer, aeronave text, data text)''')
        connection.commit()
        connection.close()

        self.database = flightPlan.BaseDeDados()
        colunas = {coluna[1] for coluna in self.database.bd.execute('PRAGMA table_info(voos)')}
        self.assertIn('bloco_segundos', colunas)

        id_voo = self.database.inserir_tbl_voo(
            'LPPT', 'LPPR', 100, '090°', 5000, 60, 1000, 2000, 'C172', '19/12/26')
        self.assertTrue(self.database.registrar_bloco_voo(id_voo, 3725))
        self.assertEqual(self.database.obter_bloco_voo(id_voo), 3725)
        self.assertEqual(
            self.database.selecionar_voos_com_bloco(),
            [('19/12/26', 'C172', 'LPPT', 'LPPR', 3725)])

    def test_duration_across_midnight_and_format_over_24_hours(self):
        inicio = datetime.datetime(2026, 12, 19, 23, 55)
        fim = datetime.datetime(2026, 12, 20, 0, 10)

        self.assertEqual(flightPlan.calcular_duracao_segundos(inicio, fim), 900)
        self.assertEqual(flightPlan.formatar_duracao(90061), '25:01:01')

    def test_csv_has_bom_semicolon_columns_and_total(self):
        conteudo = flightPlan.construir_csv_horas_voo([
            ('19/12/26', 'C172', 'LPPT', 'LPPR', 3600),
            ('20/12/26', 'PA28', 'LPPR', 'LPPT', 1800),
        ])

        self.assertTrue(conteudo.startswith('\ufeff'))
        linhas = list(csv.reader(io.StringIO(conteudo.lstrip('\ufeff')), delimiter=';'))
        self.assertEqual(linhas[0], ['Data', 'Aeronave', 'Partida', 'Chegada', 'Horas de bloco'])
        self.assertEqual(linhas[1][-1], '01:00:00')
        self.assertEqual(linhas[2][-1], '00:30:00')
        self.assertEqual(linhas[3], ['TOTAL', '', '', '', '01:30:00'])
        self.assertEqual(flightPlan.construir_csv_horas_voo([('data', 'a', 'd', 'c', None)]), '')

    def test_export_saves_csv_locally_and_opens_it_in_app(self):
        estado = {}

        class FakeTextInput:
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)

        class FakePopup:
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)
                estado['popup'] = self

            def open(self):
                estado['aberto'] = True

        database = mock.Mock()
        database.selecionar_voos_com_bloco.return_value = [
            ('19/12/26', 'C172', 'LPPT', 'LPPR', 3600)]

        with mock.patch.object(flightPlan, 'BaseDeDados', return_value=database), \
                mock.patch.object(flightPlan.App, 'get_running_app', return_value=mock.Mock(
                    user_data_dir=self.temp_dir.name)), \
                mock.patch.object(flightPlan, 'platform', 'android'), \
                mock.patch.object(flightPlan, 'TextInput', FakeTextInput), \
                mock.patch.object(flightPlan, 'Popup', FakePopup), \
                mock.patch.object(flightPlan, 'toast'):
            flightPlan.FifthWindow().exportar_horas_voo()

        ficheiros = [nome for nome in os.listdir(self.temp_dir.name) if nome.endswith('.csv')]
        self.assertEqual(len(ficheiros), 1)
        caminho = os.path.join(self.temp_dir.name, ficheiros[0])
        with open(caminho, encoding='utf-8') as ficheiro:
            conteudo = ficheiro.read()
        self.assertIn('LPPT;LPPR;01:00:00', conteudo)
        self.assertTrue(estado.get('aberto'))
        self.assertIn('LPPT;LPPR;01:00:00', estado['popup'].content.text)


if __name__ == '__main__':
    unittest.main()