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

    def test_export_saves_csv_locally_and_opens_hours_table(self):
        estado = {}

        class FakeWidget:
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)
                self.children = []

            def add_widget(self, widget):
                self.children.append(widget)

            def bind(self, **kwargs):
                self.bindings = kwargs

        class FakePopup:
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)
                estado['popup'] = self

            def open(self):
                estado['aberto'] = True

        database = mock.Mock()
        database.selecionar_voos_com_bloco.return_value = [
            ('19/12/26', 'C172', 'LPPT', 'LPPR', 3600),
            ('20/12/26', 'PA28', 'LPPR', 'LPPT', 1800)]

        with mock.patch.object(flightPlan, 'BaseDeDados', return_value=database), \
                mock.patch.object(flightPlan.App, 'get_running_app', return_value=mock.Mock(
                    user_data_dir=self.temp_dir.name)), \
                mock.patch.object(flightPlan, 'platform', 'android'), \
                mock.patch.object(flightPlan, 'BoxLayout', FakeWidget), \
                mock.patch.object(flightPlan, 'GridLayout', FakeWidget), \
                mock.patch.object(flightPlan, 'ScrollView', FakeWidget, create=True), \
                mock.patch.object(flightPlan, 'Label', FakeWidget), \
                mock.patch.object(flightPlan, 'Popup', FakePopup), \
                mock.patch.object(flightPlan, 'toast'):
            flightPlan.FifthWindow().exportar_horas_voo()

        ficheiros = [nome for nome in os.listdir(self.temp_dir.name) if nome.endswith('.csv')]
        self.assertEqual(len(ficheiros), 1)
        caminho = os.path.join(self.temp_dir.name, ficheiros[0])
        with open(caminho, encoding='utf-8') as ficheiro:
            conteudo = ficheiro.read()
        self.assertIn('LPPT;LPPR;01:00:00', conteudo)
        self.assertIn('LPPR;LPPT;00:30:00', conteudo)
        self.assertTrue(estado.get('aberto'))
        textos = []

        def recolher_textos(widget):
            if hasattr(widget, 'text'):
                textos.append(widget.text)
            for filho in getattr(widget, 'children', []):
                recolher_textos(filho)

        recolher_textos(estado['popup'].content)
        self.assertIn('Data', textos)
        self.assertIn('Aeronave', textos)
        self.assertIn('Rota', textos)
        self.assertIn('Bloco', textos)
        self.assertIn('LPPT → LPPR', textos)
        self.assertIn('Total de horas de bloco: 01:30:00', textos)
        self.assertIn('Voos registados: 2', textos)

    def test_bulk_delete_reloads_all_remaining_flights(self):
        class FakeWidget:
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)
                self.children = []

            def add_widget(self, widget):
                self.children.append(widget)

        class FakeButton(FakeWidget):
            def bind(self, **kwargs):
                self.callback = kwargs['on_release']

        class FakePopup(FakeWidget):
            def dismiss(self):
                self.dismissed = True

            def open(self):
                pass

        class FakeFlight:
            def __init__(self, id_voo):
                self.selecionado = True
                self.ids = mock.Mock()
                self.ids.id_voo.text = str(id_voo)
                self.parent = None

        flight_a = FakeFlight(1)
        flight_b = FakeFlight(2)
        class FakeResults:
            def __init__(self):
                self.children = [flight_a, flight_b]

            def remove_widget(self, widget):
                self.children.remove(widget)

        results = FakeResults()
        flight_a.parent = results
        flight_b.parent = results
        screen = mock.Mock()
        screen.ids.bx = results
        buttons = []

        def criar_botao(**kwargs):
            botao = FakeButton(**kwargs)
            buttons.append(botao)
            return botao

        database = mock.Mock()
        database.apagar_varios_dados.return_value = 2
        with mock.patch.object(flightPlan, 'MostraProcura', FakeFlight), \
                mock.patch.object(flightPlan, 'BaseDeDados', return_value=database), \
                mock.patch.object(flightPlan, 'BoxLayout', FakeWidget), \
                mock.patch.object(flightPlan, 'Label', FakeWidget), \
                mock.patch.object(flightPlan, 'Button', side_effect=criar_botao), \
                mock.patch.object(flightPlan, 'Popup', FakePopup), \
                mock.patch.object(flightPlan, 'toast'):
            flightPlan.FifthWindow.eliminar_selecionados(screen)
            buttons[0].callback(None)

        database.apagar_varios_dados.assert_called_once_with(['1', '2'])
        screen.procurar_todos.assert_called_once_with()


if __name__ == '__main__':
    unittest.main()