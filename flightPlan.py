from kivy.app import App
from kivy.uix.textinput import TextInput
from kivy.lang import Builder
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.scrollview import ScrollView
from kivy.uix.screenmanager import ScreenManager, Screen
from kivy.uix.popup import Popup
from kivy.metrics import dp
from kivy.properties import BooleanProperty, ObjectProperty
from kivy.core.window import Window
from kivy.animation import Animation
from kivy.uix.image import Image
from kivy.utils import platform
from datetime import datetime
import datetime as dt
import csv
import io
import os
import sqlite3
import time


def toast(text, duration=2):
    # Tenta usar KivyMD se dispon?vel; sen?o usa fallback simples.
    try:
        from kivymd.toast import toast as _md_toast
        _md_toast(text, duration=duration)
        return
    except Exception:
        pass
    try:
        from kivy.clock import Clock
        from kivy.uix.label import Label
        lbl = Label(text=str(text), size_hint=(None, None), padding=(16, 10))
        lbl.texture_update()
        lbl.size = (lbl.texture_size[0] + 20, lbl.texture_size[1] + 16)
        lbl.pos = ((Window.width - lbl.width) / 2, Window.height * 0.1)
        Window.add_widget(lbl)
        Clock.schedule_once(lambda dt: Window.remove_widget(lbl), float(duration or 2))
    except Exception:
        print(f"[TOAST] {text}")

import sqlite3


APP_DIR = os.path.dirname(os.path.abspath(__file__))


def resource_path(*parts):
    return os.path.join(APP_DIR, *parts)


def db_path():
    # Em Android o diret?rio da app pode ser somente-leitura; usar user_data_dir.
    try:
        app = App.get_running_app()
        if app is not None and getattr(app, "user_data_dir", None):
            base = app.user_data_dir
            os.makedirs(base, exist_ok=True)
            destino = os.path.join(base, "missoes.db")
            # Na primeira execu??o, copia a BD empacotada (se existir) para a ?rea grav?vel.
            if not os.path.exists(destino):
                origem = resource_path("missoes.db")
                if os.path.exists(origem) and os.path.abspath(origem) != os.path.abspath(destino):
                    try:
                        import shutil
                        shutil.copyfile(origem, destino)
                    except Exception:
                        pass
            return destino
    except Exception:
        pass
    return resource_path("missoes.db")


def normalizar_radial(valor):
    radial = str(valor or '').strip().rstrip('?°').strip()
    return f"{radial}°" if radial else ''


def calcular_duracao_segundos(inicio, fim):
    if inicio is None or fim is None:
        raise ValueError('As datas de início e fim são obrigatórias')
    return int((fim - inicio).total_seconds())


def formatar_duracao(segundos):
    segundos = int(segundos)
    if segundos < 0:
        raise ValueError('A duração não pode ser negativa')
    horas, resto = divmod(segundos, 3600)
    minutos, segundos = divmod(resto, 60)
    return f'{horas:02}:{minutos:02}:{segundos:02}'


def construir_csv_horas_voo(voos):
    conteudo = io.StringIO(newline='')
    escritor = csv.writer(conteudo, delimiter=';', lineterminator='\r\n')
    escritor.writerow(['Data', 'Aeronave', 'Partida', 'Chegada', 'Horas de bloco'])
    total_segundos = 0
    quantidade = 0
    for data, aeronave, partida, chegada, segundos in voos:
        if segundos is None:
            continue
        segundos = int(segundos)
        escritor.writerow([data or '', aeronave or '', partida or '', chegada or '',
                           formatar_duracao(segundos)])
        total_segundos += segundos
        quantidade += 1
    if not quantidade:
        return ''
    escritor.writerow(['TOTAL', '', '', '', formatar_duracao(total_segundos)])
    return '\ufeff' + conteudo.getvalue()


class BaseDeDados:

    def __init__(self):
        self.bd = sqlite3.connect(db_path())
        self.cursor = self.bd.cursor()
        self.tbl_voo()

    # Cria a tabela voos, onde serão armazenados os dados do voo, inseridos pelo ‘user’
    def tbl_voo(self):
        self.cursor.execute('''CREATE TABLE IF NOT EXISTS voos(IDVOO integer PRIMARY KEY AUTOINCREMENT,
                                ad_de_partida text, ad_de_chegada text, 
                                nivel_de_voo integer, radial_rumo integer, 
                                altitude_de_transicao integer, nivel_de_transicao integer, 
                                mea integer, msa integer, aeronave text, data text)''')
        self.cursor.execute('PRAGMA table_info(voos)')
        colunas = {coluna[1] for coluna in self.cursor.fetchall()}
        if 'bloco_segundos' not in colunas:
            self.cursor.execute('ALTER TABLE voos ADD COLUMN bloco_segundos integer')
        self.bd.commit()

    def registrar_bloco_voo(self, id_voo, duracao_segundos):
        if duracao_segundos is not None:
            try:
                duracao_segundos = int(duracao_segundos)
            except (TypeError, ValueError):
                return False
            if duracao_segundos < 0:
                return False
        self.cursor = self.bd.cursor()
        try:
            self.cursor.execute('UPDATE voos SET bloco_segundos=? WHERE IDVOO=?',
                                (duracao_segundos, id_voo))
            self.bd.commit()
            return self.cursor.rowcount > 0
        except sqlite3.Error as erro:
            self.bd.rollback()
            toast(f'Erro ao guardar a hora de bloco: {erro}', duration=5)
            return False
        finally:
            self.cursor.close()

    def obter_bloco_voo(self, id_voo):
        self.cursor = self.bd.cursor()
        try:
            self.cursor.execute('SELECT bloco_segundos FROM voos WHERE IDVOO=?', (id_voo,))
            resultado = self.cursor.fetchone()
            return resultado[0] if resultado else None
        except sqlite3.Error as erro:
            toast(f'Erro ao carregar a hora de bloco: {erro}', duration=5)
            return None
        finally:
            self.cursor.close()

    def selecionar_voos_com_bloco(self):
        self.cursor = self.bd.cursor()
        try:
            self.cursor.execute('''SELECT data, aeronave, ad_de_partida, ad_de_chegada,
                                         bloco_segundos
                                  FROM voos
                                  WHERE bloco_segundos IS NOT NULL
                                  ORDER BY IDVOO''')
            return self.cursor.fetchall()
        except sqlite3.Error as erro:
            toast(f'Erro ao carregar as horas de voo: {erro}', duration=5)
            return []
        finally:
            self.cursor.close()

    # Cria a tabela estimas, onde serão armazenadas as estimas, inseridas pelo ‘user’
    def inserir_tbl_voo(self, partida, destino,
                        nivelDeVoo,radialRumo,
                        altitudeDETransicao, nivelDeTransicao,
                        mea, msa, aeronave, data):
        self.cursor = self.bd.cursor()
        self.cursor.execute('''INSERT INTO voos (
                            ad_de_partida, ad_de_chegada, 
                            nivel_de_voo, radial_rumo, 
                            altitude_de_transicao, nivel_de_transicao, 
                            mea, msa, aeronave, data) VALUES (?,?,?,?,?,?,?,?,?,?)''',
                            (partida, destino, nivelDeVoo,
                            radialRumo, altitudeDETransicao,
                            nivelDeTransicao, mea, msa, aeronave, data))
        self.bd.commit()
        # Capturar o ‘ID’ gerado automaticamente
        id_voo = self.cursor.lastrowid
        self.cursor.close()
        return id_voo

    # Seleciona todos os elementos na tabela voos
    def selecionar_todos_tbl_voo(self):
        self.cursor = self.bd.cursor()
        try:
            self.cursor.execute("""
                SELECT 
                    voos.IDVOO,
                    voos.ad_de_partida, voos.ad_de_chegada,
                    voos.nivel_de_voo, voos.radial_rumo, 
                    voos.altitude_de_transicao,
                    voos.nivel_de_transicao, voos.mea, 
                    voos.msa, voos.aeronave, voos.data,
                    GROUP_CONCAT(estimas.waypoint_nome || ':' || estimas.waypoint_tempo, ' | '
                        ORDER BY estimas.IDESTIMAS) as waypoints
                FROM voos 
                LEFT JOIN estimas ON voos.IDVOO = estimas.id_voo
                GROUP BY voos.IDVOO
                ORDER BY voos.IDVOO;""")
            self.linhas = self.cursor.fetchall()
            return self.linhas
        except sqlite3.Error as erro:
            self.linhas = []
            toast(f'Erro ao carregar voos: {erro}', duration=5)
            return self.linhas
        finally:
            if self.cursor:
                self.cursor.close()

    # Seleciona um dado específico na tabela voos, com base no 'input' do 'user'
    def selecionar_det_tbl_voo(self, entrada):
        self.cursor = self.bd.cursor()
        try:
            self.cursor.execute('''
                SELECT 
                    voos.IDVOO,
                    voos.ad_de_partida, voos.ad_de_chegada,
                    voos.nivel_de_voo, voos.radial_rumo, 
                    voos.altitude_de_transicao,
                    voos.nivel_de_transicao, voos.mea, 
                    voos.msa, voos.aeronave, voos.data,
                    GROUP_CONCAT(estimas.waypoint_nome || ':' || estimas.waypoint_tempo, ' | '
                        ORDER BY estimas.IDESTIMAS) as waypoints
                FROM voos
                LEFT JOIN estimas ON voos.IDVOO = estimas.id_voo
                WHERE ad_de_partida=? OR ad_de_chegada=? OR aeronave=?
                GROUP BY voos.IDVOO
                ORDER BY voos.IDVOO''',
                                (entrada, entrada, entrada))
            self.linhas = self.cursor.fetchall()
            if self.linhas:
                toast('Voo encontrado com sucesso', duration=5)
            else:
                toast('Voo não encontrado', duration=5)
            return self.linhas
        except sqlite3.Error as erro:
            self.linhas = []
            toast(f'Erro na pesquisa: {erro}', duration=5)
            return self.linhas
        finally:
            if self.cursor:
                self.cursor.close()

    # Atualiza os dados de um específico voo na tabela voos, com base no 'ID' do voo e outros dados
    def actualizar_voo(self, partida, chegada, niv_v, rad, alt_t, niv_t, mea, msa, aeronave, data, id_voo):
        self.cursor = self.bd.cursor()
        try:
            sql = """UPDATE voos SET 
                    ad_de_partida = ?,
                    ad_de_chegada = ?,
                    nivel_de_voo = ?,
                    radial_rumo = ?,
                    altitude_de_transicao = ?,
                    nivel_de_transicao = ?,
                    mea = ?,
                    msa = ?,
                    aeronave = ?,
                    data = ?
                    WHERE IDVOO = ?"""

            valores = (partida, chegada, niv_v, rad, alt_t, niv_t,
                       mea, msa, aeronave, data, id_voo)

            self.cursor.execute(sql, valores)
            self.bd.commit()
            toast('Dados atualizados com sucesso!', duration=5)

        except sqlite3.Error as erro:
            toast('Erro ao atualizar dados!', duration=5)
            self.bd.rollback()

        finally:
            if self.cursor:
                self.cursor.close()

    # Cria tabela das estimas
    def tbl_estimas(self):
        self.cursor.execute('''CREATE TABLE IF NOT EXISTS estimas(
        IDESTIMAS integer PRIMARY KEY AUTOINCREMENT, 
        id_voo integer,
        waypoint_nome text,
        waypoint_tempo integer,
        FOREIGN KEY(id_voo) REFERENCES voos(IDVOO))''')

    # Insere valores na tabela das estimas, waypoint e tempo
    def inserir_tbl_estimas(self, waypoints, id_voo):
        self.cursor = self.bd.cursor()
        try:
            for waypoint_nome, tempo in waypoints.items():
                self.cursor.execute('''INSERT INTO estimas 
                    (id_voo, waypoint_nome, waypoint_tempo) 
                    VALUES (?, ?, ?)''', (id_voo, waypoint_nome, tempo))
            self.bd.commit()
        except sqlite3.Error as erro:
            toast("Erro ao inserir waypoints", duration=5)
            self.bd.rollback()
        finally:
            self.cursor.close()

    # Atualiza as estimas de um voo, com base no 'ID' do voo
    def actualizar_estimas(self, waypoints, id_voo):
        self.cursor = self.bd.cursor()
        try:
            # Remove estimas antigas
            self.cursor.execute("DELETE FROM estimas WHERE id_voo = ?", (id_voo,))

            if isinstance(waypoints, str) and waypoints and waypoints != 'N/A':
                # Primeiro, dividimos pelos espaços para separar os pares
                pares = [p.strip() for p in waypoints.split()]
                for par in pares:
                    # Encontra a posição do último ':'
                    ultima_posicao = par.rfind(':')

                    if ultima_posicao != -1:
                        waypoint_nome = par[:ultima_posicao].strip()
                        tempo = par[ultima_posicao + 1:].strip()

                        self.cursor.execute("""
                            INSERT INTO estimas (id_voo, waypoint_nome, waypoint_tempo)
                            VALUES (?, ?, ?)""",
                                            (id_voo, waypoint_nome, tempo))

            self.bd.commit()
            toast('Waypoints atualizados com sucesso!', duration=8)
            return True

        except sqlite3.Error as error:
            print(f"Erro SQLite: {error}")
            self.bd.rollback()
            toast('Erro ao atualizar waypoints!', duration=8)
            return False

        finally:
            if self.cursor:
                self.cursor.close()

    # Retorna as estimas associadas a um voo específico, com base no 'ID' do voo
    def selecionar_estimas_por_voo(self, id_voo):

        self.cursor = self.bd.cursor()
        try:
            self.cursor.execute("""
                SELECT waypoint_nome, waypoint_tempo 
                FROM estimas 
                WHERE id_voo = ? 
                ORDER BY IDESTIMAS""", (id_voo,))
            estimas = self.cursor.fetchall()
            return estimas if estimas else []
        except sqlite3.Error as erro:
            toast(f"Erro ao selecionar estimas: {erro}", duration=5)
            return []
        finally:
            self.cursor.close()

    def copiar_estimas(self, id_origem, id_destino):
        estimas = self.selecionar_estimas_por_voo(id_origem)
        if not estimas:
            return True
        self.cursor = self.bd.cursor()
        try:
            for nome, tempo in estimas:
                self.cursor.execute("""
                    INSERT INTO estimas (id_voo, waypoint_nome, waypoint_tempo)
                    VALUES (?, ?, ?)""", (id_destino, nome, tempo))
            self.bd.commit()
            return True
        except sqlite3.Error as erro:
            toast(f"Erro ao copiar estimas: {erro}", duration=5)
            self.bd.rollback()
            return False
        finally:
            if self.cursor:
                self.cursor.close()

    # Retorna o 'ID' do último voo inserido na base de dados
    def obter_ultimo_id_voo(self):

        self.cursor = self.bd.cursor()
        try:
            self.cursor.execute("SELECT MAX(IDVOO) FROM voos")
            ultimo_id = self.cursor.fetchone()[0]
            return ultimo_id if ultimo_id else 0
        except sqlite3.Error as erro:
            print("Erro ao obter último ID:", erro)
            return 0
        finally:
            self.cursor.close()

    # Apaga o registro selecionado com base no seu 'ID'
    def apagar_dados(self, id_dados):
        self.cursor = self.bd.cursor()
        try:
            # Primeiro, apagar registros relacionados na tabela estimas
            self.cursor.execute("DELETE FROM estimas WHERE id_voo = ?", (id_dados,))

            # Depois, apagar o registro na tabela voos
            self.cursor.execute("DELETE FROM voos WHERE IDVOO = ?", (id_dados,))

            self.bd.commit()
            toast('Dados apagados com sucesso!', duration=5)
            return True
        except sqlite3.Error as error:
            toast(f'Erro ao apagar dados: {error}', duration=5)
            self.bd.rollback()
            return False
        finally:
            if self.cursor:
                self.cursor.close()

    def apagar_varios_dados(self, ids_voo):
        try:
            ids = tuple(dict.fromkeys(int(id_voo) for id_voo in ids_voo))
        except (TypeError, ValueError):
            toast('Identificadores de voo inválidos', duration=5)
            return 0

        if not ids:
            return 0

        self.cursor = self.bd.cursor()
        placeholders = ','.join('?' for _ in ids)
        try:
            self.tbl_estimas()
            self.cursor.execute(
                f"DELETE FROM estimas WHERE id_voo IN ({placeholders})", ids)
            self.cursor.execute(
                f"DELETE FROM voos WHERE IDVOO IN ({placeholders})", ids)
            apagados = self.cursor.rowcount
            self.bd.commit()
            return apagados
        except sqlite3.Error as error:
            toast(f'Erro ao apagar voos: {error}', duration=5)
            self.bd.rollback()
            return 0
        finally:
            if self.cursor:
                self.cursor.close()


class MainWindow(Screen):

    def on_pre_enter(self):
        Window.bind(on_request_close=self.sair)

    def iniciar_voo(self):
        # Duplica o ?ltimo voo (como em Ativar) e abre o ecr? de voo com novo ID.
        bd = BaseDeDados()
        bd.selecionar_todos_tbl_voo()
        linhas = bd.linhas or []
        if not linhas:
            toast('Nenhum voo encontrado. Crie um plano primeiro.', duration=5)
            return

        ultimo = linhas[-1]
        # ?ndices: 0 id,1 partida,2 chegada,3 nivel_voo,4 radial,5 alt_trans,6 niv_trans,7 mea,8 msa,9 aeronave,10 data,11 waypoints
        data_ativar = dt.datetime.now().strftime("%d/%m/%y")
        try:
            novo_id = bd.inserir_tbl_voo(
                ultimo[1],  # partida
                ultimo[2],  # chegada
                ultimo[3],  # nivel_voo
                ultimo[4],  # radial
                ultimo[5],  # alt_trans
                ultimo[6],  # niv_trans
                ultimo[7],  # mea
                ultimo[8],  # msa
                ultimo[9],  # aeronave
                data_ativar
            )
        except sqlite3.Error as erro:
            toast(f'Erro ao duplicar voo: {erro}', duration=5)
            return

        bd.copiar_estimas(ultimo[0], novo_id)
        App.get_running_app().id_voo_atual = novo_id
        toast('Voo duplicado. Iniciando...', duration=3)
        self.manager.transition.direction = 'left'
        self.manager.current = 'voo'

    def sair(self, *args, **kwargs):
        self.card = BoxLayout(orientation='vertical')  # contem a imagem
        self.botao = BoxLayout(padding=(25, 5), spacing=10)  # contem os botões

        self.pop = Popup(title='Você deseja mesmo sair?', title_color=[0, 1, 0, 1], content=self.card, size_hint=(0.85, 0.45))

        self.imagem = Image(source=resource_path('alerta1.jpg'))
        self.continua = Button(text='Não', size_hint=(0.5, 0.60), on_release=self.pop.dismiss)
        self.botao.add_widget(Button(text='Sim', size_hint=(0.5, 0.60), on_release=App.get_running_app().stop))

        self.botao.add_widget(self.continua)

        self.card.add_widget(self.imagem)
        self.card.add_widget(self.botao)

        self.animar = Animation(opacity=1, duration=0.2, t='out_back')
        self.pop.opacity = 0
        self.animar.start(self.pop)
        self.pop.open()
        return True


class SecondWindow(Screen):  # Página para inserir os dados do plano de voo

    partida = ObjectProperty(None)
    destino = ObjectProperty(None)
    nivelDeVoo = ObjectProperty(None)
    radialRumo = ObjectProperty(None)
    altitudeDeTransicao = ObjectProperty(None)
    nivelDeTransicao = ObjectProperty(None)
    mea = ObjectProperty(None)
    msa = ObjectProperty(None)
    aeronave = ObjectProperty(None)

    id_voo = None

    def _limpar_campos(self):
        self.partida.text = ''
        self.destino.text = ''
        self.nivelDeVoo.text = ''
        self.radialRumo.text = ''
        self.altitudeDeTransicao.text = ''
        self.nivelDeTransicao.text = ''
        self.mea.text = ''
        self.msa.text = ''
        self.aeronave.text = ''

    def avancar(self):
        ad_partida = (self.partida.text or '').strip().upper()
        ad_chegada = (self.destino.text or '').strip().upper()
        if not ad_partida or not ad_chegada:
            toast('Preencha pelo menos AD de partida e AD de chegada', duration=4)
            return

        data_voo = dt.datetime.now().strftime("%d/%m/%y")
        radial = normalizar_radial(self.radialRumo.text)

        bd = BaseDeDados()
        bd.tbl_voo()
        try:
            novo_id = bd.inserir_tbl_voo(
                ad_partida,
                ad_chegada,
                (self.nivelDeVoo.text or '').strip(),
                radial,
                (self.altitudeDeTransicao.text or '').strip(),
                (self.nivelDeTransicao.text or '').strip(),
                (self.mea.text or '').strip(),
                (self.msa.text or '').strip(),
                (self.aeronave.text or '').strip().upper(),
                data_voo,
            )
        except sqlite3.Error as erro:
            toast(f'Erro ao gravar voo: {erro}', duration=5)
            return

        SecondWindow.id_voo = novo_id
        App.get_running_app().id_voo_atual = novo_id
        self._limpar_campos()
        toast('Plano de voo criado. Adicione os waypoints.', duration=4)


class ThirdWindow(Screen):  # Página para inserir os waypoints e tempos

    wypt = ObjectProperty(None)
    estima = ObjectProperty(None)
    lista = ObjectProperty(None)
    label = ObjectProperty(None)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.lista_rotas = {}

    def add_waypoint(self):
        nome = (self.wypt.text or '').strip()
        tempo = (self.estima.text or '').strip()
        if not nome or not tempo:
            toast('Preencha o waypoint e a estima (minutos)', duration=4)
            return
        if not tempo.isdigit():
            toast('A estima deve ser um número inteiro (minutos)', duration=4)
            return
        self.ids.box.add_widget(Rota(nome, tempo))
        self.lista_rotas[nome] = tempo
        self.wypt.text = ''
        self.estima.text = ''

    def remover_waypoint(self, waypoint):
        chave = waypoint.ids.label.text
        self.ids.box.remove_widget(waypoint)
        self.lista_rotas.pop(chave, None)

    def avancar(self):
        id_voo = getattr(App.get_running_app(), 'id_voo_atual', None) or SecondWindow.id_voo
        if not id_voo:
            toast('Nenhum voo selecionado/criado para associar waypoints', duration=5)
            return
        if not self.lista_rotas:
            toast('Adicione pelo menos um waypoint', duration=4)
            return
        bd = BaseDeDados()
        bd.tbl_estimas()
        bd.inserir_tbl_estimas(self.lista_rotas, id_voo)
        self.lista_rotas.clear()
        self.ids.box.clear_widgets()
        toast('Waypoints guardados com sucesso', duration=4)


class FourthWindow(Screen):  # Página para uso do plano inserido (botão iniciar)

    rota = ObjectProperty(None)
    min_enrout = ObjectProperty(None)
    flt_level = ObjectProperty(None)
    min_sec = ObjectProperty(None)
    hdg = ObjectProperty(None)
    alt_trans = ObjectProperty(None)
    via = ObjectProperty(None)
    niv_trans = ObjectProperty(None)
    arranque = ObjectProperty(None)
    descolagem = ObjectProperty(None)
    aterragem = ObjectProperty(None)
    corte = ObjectProperty(None)
    fltime = ObjectProperty(None)
    blktime = ObjectProperty(None)

    sms1 = 'Você já descolou.'
    sms2 = 'Você ainda não deu start.'
    sms3 = 'Você ainda não descolou.'
    sms4 = 'Você ainda não aterrou.'

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.horas = {'START': None, 'DESCOLAGEM': None, 'ATERRAGEM': None, 'CORTE': None}
        self.instantes = {'START': None, 'DESCOLAGEM': None, 'ATERRAGEM': None, 'CORTE': None}
        self.eet = []
        self.data_desc = None

    def on_pre_enter(self):
        self.entrada()

    def on_pre_leave(self, *args):
        self.saida()

    def _limpar_tempos(self):
        self.ids.box2.clear_widgets()
        self.ids.box2_1.clear_widgets()
        self.ids.box2_2.clear_widgets()
        self.ids.box2_3.clear_widgets()
        self.ids.cx.clear_widgets()
        self.fltime.text = "- HORA DE VOO - "
        self.blktime.text = "- HORA BLOCO - "
        self.horas = {'START': None, 'DESCOLAGEM': None, 'ATERRAGEM': None, 'CORTE': None}
        self.instantes = {'START': None, 'DESCOLAGEM': None, 'ATERRAGEM': None, 'CORTE': None}
        self.data_desc = None

    def entrada(self):
        self._limpar_tempos()
        bd = BaseDeDados()
        bd.selecionar_todos_tbl_voo()
        linhas = bd.linhas or []
        id_do_voo = getattr(App.get_running_app(), 'id_voo_atual', None) or bd.obter_ultimo_id_voo()

        voo = None
        for linha in linhas:
            if str(linha[0]) == str(id_do_voo):
                voo = linha
                break
        if voo is None and linhas:
            voo = linhas[-1]
            id_do_voo = voo[0]

        if not voo:
            self.rota.text = 'Sem plano de voo'
            self.min_enrout.text = self.flt_level.text = self.min_sec.text = ''
            self.hdg.text = self.alt_trans.text = self.via.text = self.niv_trans.text = ''
            self.eet = []
            toast('Nenhum voo encontrado. Crie ou ative um plano.', duration=5)
            return

        App.get_running_app().id_voo_atual = id_do_voo
        bloco_segundos = bd.obter_bloco_voo(id_do_voo)
        if bloco_segundos is not None:
            self.blktime.text = "- HORA BLOCO - \n\n       " + formatar_duracao(bloco_segundos)
        self.eet = bd.selecionar_estimas_por_voo(id_do_voo) or []

        # Índices: 0 id,1 partida,2 chegada,3 nivel_voo,4 radial,5 alt_trans,6 niv_trans,7 mea,8 msa,9 aeronave,10 data,11 waypoints
        self.rota.text = f"{voo[1]} / {voo[2]}"
        self.flt_level.text = f"FL - {voo[3]}"
        self.hdg.text = f"Rumo/Radial - {normalizar_radial(voo[4])}"
        self.alt_trans.text = f"Alt/trans - {voo[5]}'"
        self.niv_trans.text = f"Niv/trans - {voo[6]}"
        self.min_enrout.text = f"MEA - {voo[7]}"
        self.min_sec.text = f"MSA - {voo[8]}'"
        self.via.text = f"Via - {self.eet[0][0]}" if self.eet else "Via - N/A"

        for nome, _tempo in self.eet:
            self.ids.cx.add_widget(Relogio(text=str(nome)))

    def mensagem(self, msg):
        card = BoxLayout(orientation='vertical')
        card.add_widget(Label(text=msg))
        botao = BoxLayout(padding=(25, 5))
        pop = Popup(title='Operação inválida.', title_color=[1, 0, 0, 1], content=card,
                    size_hint=(0.85, 0.35))
        botao.add_widget(Button(text='SAIR', size_hint=(0.5, 0.7), on_release=pop.dismiss))
        card.add_widget(botao)
        pop.open()

    def saida(self):
        # Widgets são limpos no próximo on_pre_enter; nada a fazer aqui.
        return

    def hora_start(self):
        if self.horas['DESCOLAGEM'] is not None:
            self.mensagem(self.sms1)
            return
        if self.horas['START'] is None:
            instante_start = dt.datetime.now()
            data_start = instante_start.strftime("%H:%M:%S")
            self.ids.box2.clear_widgets()
            self.ids.box2.add_widget(Relogio(data_start))
            self.horas['START'] = data_start
            self.instantes['START'] = instante_start
        else:
            self.ids.box2.clear_widgets()
            self.horas['START'] = None
            self.instantes['START'] = None

    def hora_descolagem(self):
        if self.horas['START'] is None:
            self.mensagem(self.sms2)
            return
        if self.horas['DESCOLAGEM'] is None:
            instante_descolagem = dt.datetime.now()
            self.data_desc = instante_descolagem.strftime("%H:%M:%S")
            self.ids.box2_1.clear_widgets()
            self.ids.box2_1.add_widget(Relogio(self.data_desc))
            self.horas['DESCOLAGEM'] = self.data_desc
            self.instantes['DESCOLAGEM'] = instante_descolagem
            self.ids.cx.clear_widgets()
            self.dar_estima()
        elif self.horas['ATERRAGEM'] is None:
            self.ids.box2_1.clear_widgets()
            self.horas['DESCOLAGEM'] = None
            self.instantes['DESCOLAGEM'] = None
            self.data_desc = None
            self.ids.cx.clear_widgets()
            for nome, _tempo in self.eet:
                self.ids.cx.add_widget(Relogio(text=str(nome)))

    def hora_aterragem(self):
        if self.horas['DESCOLAGEM'] is None:
            self.mensagem(self.sms3)
            return
        if self.horas['ATERRAGEM'] is None:
            instante_aterragem = dt.datetime.now()
            data_aterr = instante_aterragem.strftime("%H:%M:%S")
            self.ids.box2_2.clear_widgets()
            self.ids.box2_2.add_widget(Relogio(data_aterr))
            self.horas['ATERRAGEM'] = data_aterr
            self.instantes['ATERRAGEM'] = instante_aterragem
            duracao_voo = calcular_duracao_segundos(self.instantes['DESCOLAGEM'], instante_aterragem)
            self.fltime.text = "- HORA DE VOO - \n\n" + "       " + formatar_duracao(duracao_voo)
        elif self.horas['CORTE'] is None:
            self.ids.box2_2.clear_widgets()
            self.horas['ATERRAGEM'] = None
            self.instantes['ATERRAGEM'] = None
            self.fltime.text = "- HORA DE VOO - "

    def hora_corte(self):
        if self.horas['ATERRAGEM'] is None:
            self.mensagem(self.sms4)
            return
        if self.horas['CORTE'] is None:
            instante_corte = dt.datetime.now()
            try:
                duracao_bloco = calcular_duracao_segundos(self.instantes['START'], instante_corte)
            except ValueError:
                toast('Registe novamente o START deste voo antes do corte', duration=5)
                return
            if duracao_bloco < 0:
                toast('A hora de corte não pode ser anterior ao START', duration=5)
                return
            id_voo = getattr(App.get_running_app(), 'id_voo_atual', None)
            if not id_voo or not BaseDeDados().registrar_bloco_voo(id_voo, duracao_bloco):
                toast('Não foi possível guardar a hora de bloco', duration=5)
                return
            data_corte = instante_corte.strftime("%H:%M:%S")
            self.ids.box2_3.clear_widgets()
            self.ids.box2_3.add_widget(Relogio(data_corte))
            self.horas['CORTE'] = data_corte
            self.instantes['CORTE'] = instante_corte
            self.blktime.text = "- HORA BLOCO - \n\n" + "       " + formatar_duracao(duracao_bloco)
        else:
            id_voo = getattr(App.get_running_app(), 'id_voo_atual', None)
            if id_voo and not BaseDeDados().registrar_bloco_voo(id_voo, None):
                toast('Não foi possível remover a hora de bloco guardada', duration=5)
                return
            self.ids.box2_3.clear_widgets()
            self.horas['CORTE'] = None
            self.instantes['CORTE'] = None
            self.blktime.text = "- HORA BLOCO - "

    def dar_estima(self):
        if not self.data_desc:
            return
        base = datetime.strptime(self.data_desc, "%H:%M:%S")
        acumulado = base
        for nome, tempo in self.eet:
            try:
                minutos = int(str(tempo).strip())
            except (TypeError, ValueError):
                minutos = 0
            acumulado = acumulado + dt.timedelta(minutes=minutos)
            self.ids.cx.add_widget(Pontos(text=str(nome), text2=acumulado.strftime("%H:%M")))


class FifthWindow(Screen):  # janela para procurar um voo (botão procurar)
    posicao = ObjectProperty(None)
    todos_selecionados = BooleanProperty(False)
    data = 'Data'
    acft = 'Aeronave'
    dep = 'Partida'
    arr = 'Chegada'
    fl = 'FL'
    rad = 'Radial'
    alt_trans = 'Alt/T'
    niv_trans = 'Niv/T'
    min_enrout = 'MEA'
    min_safe = 'MSA'
    estimas = 'Estimas'

    def selecionar_todos(self, selecionado):
        voos = [widget for widget in self.ids.bx.children
                if isinstance(widget, MostraProcura)]
        for voo in voos:
            voo.selecionado = selecionado
        self.atualizar_estado_selecao()

    def atualizar_estado_selecao(self, *args):
        voos = [widget for widget in self.ids.bx.children
                if isinstance(widget, MostraProcura)]
        self.todos_selecionados = bool(voos) and all(
            voo.selecionado for voo in voos)
        cabecalho = next((widget for widget in self.ids.bx.children
                          if isinstance(widget, ListaProcura)), None)
        if cabecalho:
            cabecalho.ids.selecionar_todos.state = (
                'down' if self.todos_selecionados else 'normal')

    def _cabecalho(self):
        if not self.ids.bx.children:
            self.ids.bx.add_widget(ListaProcura(self.data, self.acft, self.dep, self.arr,
                                                self.fl, self.rad, self.alt_trans,
                                                self.niv_trans, self.min_enrout, self.min_safe,
                                                self.estimas, selection_screen=self))

    def _preencher(self, linhas):
        self.todos_selecionados = False
        self.ids.bx.clear_widgets()
        self._cabecalho()
        for linha in linhas:
            # SELECT: 0 id,1 partida,2 chegada,3 nivel_voo,4 radial,5 alt_trans,6 niv_trans,7 mea,8 msa,9 aeronave,10 data,11 waypoints
            self.ids.bx.add_widget(MostraProcura(
                linha[1], linha[2], linha[3], linha[4], linha[5], linha[6],
                linha[7], linha[8], linha[9], linha[10], linha[11], linha[0],
                selection_screen=self
            ))

    def procurar_todos(self):
        bd = BaseDeDados()
        bd.selecionar_todos_tbl_voo()
        linhas = bd.linhas or []
        if not linhas:
            self.todos_selecionados = False
            self.ids.bx.clear_widgets()
            toast('Sem voos na lista', duration=5)
            return
        self._preencher(linhas)

    def procura_detalhada(self):
        termo = (self.posicao.text or '').upper().strip()
        if not termo:
            toast('Indique a AD (partida/chegada) ou a aeronave', duration=4)
            return
        bd = BaseDeDados()
        linhas = bd.selecionar_det_tbl_voo(termo)
        self.posicao.text = ''
        if not linhas:
            self.ids.bx.clear_widgets()
            return
        self._preencher(linhas)

    def exportar_horas_voo(self, *args):
        bd = BaseDeDados()
        voos = bd.selecionar_voos_com_bloco()
        conteudo = construir_csv_horas_voo(voos)
        if not conteudo:
            toast('Ainda não há voos com hora de bloco registada', duration=5)
            return

        nome_ficheiro = 'horas_de_voo_' + datetime.now().strftime('%Y%m%d_%H%M%S') + '.csv'
        app = App.get_running_app()
        pasta = getattr(app, 'user_data_dir', None) or APP_DIR
        caminho = os.path.join(pasta, nome_ficheiro)
        try:
            os.makedirs(pasta, exist_ok=True)
            with open(caminho, 'w', encoding='utf-8', newline='') as ficheiro:
                ficheiro.write(conteudo)
        except OSError as erro:
            toast(f'Erro ao guardar o CSV: {erro}', duration=5)
            return
        try:
            self._abrir_tabela_horas_voo(voos)
        except Exception as erro:
            toast(f'CSV guardado localmente, mas não foi possível abrir a tabela: {erro}', duration=7)
            return
        toast('CSV guardado localmente; tabela de horas de voo aberta', duration=5)

    def _abrir_tabela_horas_voo(self, voos):
        registos = [
            (data or '', aeronave or '', f'{partida or ""} → {chegada or ""}',
             formatar_duracao(segundos))
            for data, aeronave, partida, chegada, segundos in voos
            if segundos is not None
        ]
        total_segundos = sum(int(voo[4]) for voo in voos if voo[4] is not None)

        conteudo = BoxLayout(orientation='vertical', padding=dp(8), spacing=dp(6))
        conteudo.add_widget(Label(
            text=f'Voos registados: {len(registos)}', size_hint_y=None, height=dp(26)))
        conteudo.add_widget(Label(
            text=f'Total de horas de bloco: {formatar_duracao(total_segundos)}',
            bold=True, size_hint_y=None, height=dp(28)))

        tabela = GridLayout(
            cols=1, size_hint_y=None, spacing=dp(2), padding=dp(4),
            height=dp((len(registos) + 1) * 42 + len(registos) * 2 + 8))

        def adicionar_linha(valores, cabecalho=False):
            linha = BoxLayout(
                orientation='horizontal', size_hint_y=None,
                height=dp(42), spacing=dp(2))
            for valor, peso in zip(valores, (0.23, 0.23, 0.32, 0.22)):
                celula = Label(
                    text=str(valor), bold=cabecalho, size_hint_x=peso,
                    halign='center', valign='middle', shorten=True)
                celula.bind(size=lambda widget, *_: setattr(widget, 'text_size', widget.size))
                linha.add_widget(celula)
            tabela.add_widget(linha)

        adicionar_linha(('Data', 'Aeronave', 'Rota', 'Bloco'), cabecalho=True)
        for registo in registos:
            adicionar_linha(registo)

        scroll = ScrollView(do_scroll_x=False, do_scroll_y=True, bar_width=dp(6))
        scroll.add_widget(tabela)
        conteudo.add_widget(scroll)
        popup = Popup(title='Horas de voo', content=conteudo,
                      size_hint=(0.96, 0.9), auto_dismiss=True)
        popup.open()

    def eliminar_selecionados(self, *args):
        selecionados = [
            widget for widget in self.ids.bx.children
            if isinstance(widget, MostraProcura) and widget.selecionado
        ]
        if not selecionados:
            toast('Seleccione pelo menos um voo para eliminar', duration=4)
            return

        ids_voo = [widget.ids.id_voo.text for widget in selecionados]
        quantidade = len(ids_voo)
        conteudo = BoxLayout(orientation='vertical', padding=10, spacing=10)
        conteudo.add_widget(Label(
            text=f'Tem certeza que deseja eliminar os {quantidade} voos seleccionados?'))
        botoes = BoxLayout(orientation='horizontal', size_hint_y=None, height=48, spacing=10)
        popup = Popup(title='Confirmar eliminação', content=conteudo, size_hint=(0.9, 0.35))

        def confirmar(*_args):
            bd = BaseDeDados()
            apagados = bd.apagar_varios_dados(ids_voo)
            if not apagados:
                popup.dismiss()
                return
            popup.dismiss()
            toast(f'{apagados} voo(s) eliminado(s) com sucesso', duration=4)
            self.procurar_todos()

        btn_eliminar = Button(text='Eliminar', size_hint_y=None, height=44)
        btn_cancelar = Button(text='Cancelar', size_hint_y=None, height=44)
        btn_eliminar.bind(on_release=confirmar)
        btn_cancelar.bind(on_release=popup.dismiss)
        botoes.add_widget(btn_eliminar)
        botoes.add_widget(btn_cancelar)
        conteudo.add_widget(botoes)
        popup.open()


class Rota(BoxLayout):
    label = ObjectProperty(None)
    eta = ObjectProperty(None)

    def __init__(self, text='', text2='', **kwargs):
        super(Rota, self).__init__(**kwargs)
        self.ids.label.text = text
        self.ids.eta.text = text2


class MostraProcura(BoxLayout):
    selecionado = BooleanProperty(False)
    selection_screen = ObjectProperty(None)
    data = ObjectProperty(None)
    aeronave = ObjectProperty(None)
    partida = ObjectProperty(None)
    chegada = ObjectProperty(None)
    radial = ObjectProperty(None)
    nivel_v = ObjectProperty(None)
    nivel_t = ObjectProperty(None)
    alt_t = ObjectProperty(None)
    msa = ObjectProperty(None)
    mea = ObjectProperty(None)
    est = ObjectProperty(None)
    id_voo = ObjectProperty(None)

    def __init__(self, text='', text2='', text3='',
                 text4='', text5='', text6='',
                 text7='', text8='', text9='',
                 text10='', text11='', text12='', **kwargs):
        super(MostraProcura, self).__init__(**kwargs)
        # ordem recebida: 1 partida,2 chegada,3 nivel_voo,4 radial,5 alt_trans,6 niv_trans,7 mea,8 msa,9 aeronave,10 data,11 waypoints,0 id
        self.ids.partida.text = str(text)
        self.ids.chegada.text = str(text2)
        self.ids.nivel_v.text = str(text3)
        self.ids.radial.text = normalizar_radial(text4)
        self.ids.alt_t.text = str(text5)
        self.ids.nivel_t.text = str(text6)
        self.ids.mea.text = str(text7)
        self.ids.msa.text = str(text8)
        self.ids.aeronave.text = str(text9)
        self.ids.data.text = str(text10)
        self.ids.est.text = str(text11) if text11 else 'N/A'
        self.ids.id_voo.text = str(text12)

    def editar_dados(self):
        content = BoxLayout(orientation='vertical', spacing=10, padding=10)

        campos = [
            ('Data', self.ids.data.text),
            ('Aeronave', self.ids.aeronave.text),
            ('Partida', self.ids.partida.text),
            ('Chegada', self.ids.chegada.text),
            ('Radial', self.ids.radial.text),
            ('Nível de Voo', self.ids.nivel_v.text),
            ('Nível de Transição', self.ids.nivel_t.text),
            ('Altitude de Transição', self.ids.alt_t.text),
            ('MSA', self.ids.msa.text),
            ('MEA', self.ids.mea.text),
            ('Estimas', self.ids.est.text),
        ]

        self.campos_edicao = {}
        for label_texto, valor in campos:
            linha = BoxLayout(orientation='horizontal', size_hint_y=None, height=40)
            label = Label(text=label_texto, size_hint_x=0.4, halign='right', valign='middle')
            label.bind(size=label.setter('text_size'))
            text_input = TextInput(text=valor if valor else '', multiline=False, size_hint_x=0.6,
                                   height=30, padding=[10, 5, 10, 5])
            self.campos_edicao[label_texto] = text_input
            linha.add_widget(label)
            linha.add_widget(text_input)
            content.add_widget(linha)

        self.popup = Popup(title='Editar Dados do Voo', content=content,
                           size_hint=(0.95, 0.95))

        botoes = BoxLayout(orientation='horizontal', size_hint_y=None, height=60, spacing=20, padding=[10, 10])
        botoes.add_widget(Button(text='Salvar', size_hint=(0.2, 1), on_release=self.salvar_edicao))
        botoes.add_widget(Button(text='Eliminar', size_hint=(0.2, 1),
                                 on_release=lambda x: self.apagar_edicao(self.ids.id_voo.text)))
        botoes.add_widget(Button(text='Ativar', size_hint=(0.2, 1), on_release=self.ativar_voo))
        botoes.add_widget(Button(text='Cancelar', size_hint=(0.2, 1), on_release=self.popup.dismiss))
        content.add_widget(botoes)
        self.popup.open()

    def _ler_campos(self):
        return {
            'data': self.campos_edicao['Data'].text.strip(),
            'aeronave': self.campos_edicao['Aeronave'].text.strip().upper(),
            'partida': self.campos_edicao['Partida'].text.strip().upper(),
            'chegada': self.campos_edicao['Chegada'].text.strip().upper(),
            'radial': normalizar_radial(self.campos_edicao['Radial'].text),
            'nivel_v': self.campos_edicao['Nível de Voo'].text.strip(),
            'nivel_t': self.campos_edicao['Nível de Transição'].text.strip(),
            'alt_t': self.campos_edicao['Altitude de Transição'].text.strip(),
            'msa': self.campos_edicao['MSA'].text.strip(),
            'mea': self.campos_edicao['MEA'].text.strip(),
            'est': self.campos_edicao['Estimas'].text.strip(),
        }

    def _aplicar_campos(self, c):
        self.ids.data.text = c['data']
        self.ids.aeronave.text = c['aeronave']
        self.ids.partida.text = c['partida']
        self.ids.chegada.text = c['chegada']
        self.ids.radial.text = c['radial']
        self.ids.nivel_v.text = c['nivel_v']
        self.ids.nivel_t.text = c['nivel_t']
        self.ids.alt_t.text = c['alt_t']
        self.ids.msa.text = c['msa']
        self.ids.mea.text = c['mea']
        self.ids.est.text = c['est'] if c['est'] else 'N/A'

    def salvar_edicao(self, *args):
        c = self._ler_campos()
        self._aplicar_campos(c)

        bd = BaseDeDados()
        bd.actualizar_voo(c['partida'], c['chegada'], c['nivel_v'], c['radial'],
                          c['alt_t'], c['nivel_t'], c['mea'], c['msa'],
                          c['aeronave'], c['data'], self.ids.id_voo.text)
        bd.actualizar_estimas(c['est'], self.ids.id_voo.text)
        self.popup.dismiss()

    def apagar_edicao(self, id_voo):
        def confirmar_exclusao(instance):
            bd = BaseDeDados()
            ok = bd.apagar_dados(id_voo)
            if not ok:
                return
            parent = self.parent
            if parent:
                parent.remove_widget(self)
            popup_confirmacao.dismiss()
            if hasattr(self, 'popup'):
                self.popup.dismiss()

        content = BoxLayout(orientation='vertical', padding=10, spacing=10)
        content.add_widget(Label(text='Tem certeza que deseja apagar este registro?'))

        botoes = BoxLayout(orientation='horizontal', spacing=10)
        btn_sim = Button(text='Sim', size_hint=(0.5, None), height=40)
        btn_nao = Button(text='Não', size_hint=(0.5, None), height=40)
        btn_sim.bind(on_release=confirmar_exclusao)
        botoes.add_widget(btn_sim)
        botoes.add_widget(btn_nao)
        content.add_widget(botoes)

        popup_confirmacao = Popup(title='Confirmar exclusão',
                                  title_color=(1, 0, 0, 1),
                                  content=content,
                                  size_hint=(0.9, 0.35))
        btn_nao.bind(on_release=popup_confirmacao.dismiss)
        popup_confirmacao.open()

    def ativar_voo(self, *args):
        # Duplica o voo selecionado como um novo registo e torna-o o voo ativo
        c = self._ler_campos() if hasattr(self, 'campos_edicao') else {
            'data': self.ids.data.text, 'aeronave': self.ids.aeronave.text,
            'partida': self.ids.partida.text, 'chegada': self.ids.chegada.text,
            'radial': self.ids.radial.text, 'nivel_v': self.ids.nivel_v.text,
            'nivel_t': self.ids.nivel_t.text, 'alt_t': self.ids.alt_t.text,
            'msa': self.ids.msa.text, 'mea': self.ids.mea.text, 'est': self.ids.est.text,
        }
        self._aplicar_campos(c)

        data_ativar_voo = dt.datetime.now().strftime("%d/%m/%y")
        bd = BaseDeDados()
        novo_id = bd.inserir_tbl_voo(
            c['partida'], c['chegada'], c['nivel_v'], c['radial'],
            c['alt_t'], c['nivel_t'], c['mea'], c['msa'], c['aeronave'], data_ativar_voo
        )
        if c['est'] and c['est'] != 'N/A':
            bd.actualizar_estimas(c['est'], novo_id)

        App.get_running_app().id_voo_atual = novo_id
        toast('Voo ativado. Abrindo plano...', duration=4)
        self.popup.dismiss()
        App.get_running_app().root.current = 'voo'


class ListaProcura(BoxLayout):
    selection_screen = ObjectProperty(None)
    data = ObjectProperty(None)
    acft = ObjectProperty(None)
    dep = ObjectProperty(None)
    arr = ObjectProperty(None)
    fl  = ObjectProperty(None)
    rad = ObjectProperty(None)
    alt_trans = ObjectProperty(None)
    niv_trans = ObjectProperty(None)
    min_enrout = ObjectProperty(None)
    min_safe = ObjectProperty(None)
    estimas = ObjectProperty(None)

    def __init__(self, text='', text2='',
                 text3='', text4='', text5='',
                 text6='', text7='', text8='',
                 text9='', text10='', text11='',
                 **kwargs):
        super(ListaProcura, self).__init__(**kwargs)
        self.ids.data.text = text
        self.ids.acft.text = text2
        self.ids.dep.text = text3
        self.ids.arr.text = text4
        self.ids.fl.text = text5
        self.ids.rad.text = text6
        self.ids.alt_trans.text = text7
        self.ids.niv_trans.text = text8
        self.ids.min_enrout.text = text9
        self.ids.min_safe.text = text10
        self.ids.estimas.text = text11


class Pontos(BoxLayout):
    pto = ObjectProperty(None)
    temp = ObjectProperty(None)

    def __init__(self, text='', text2='', **kwargs):
        super(Pontos, self).__init__(**kwargs)
        self.ids.pto.text = text
        self.ids.temp.text = text2


class Relogio(GridLayout):
    # Para cronometrar o tempo os tempos: start, taxi, T\O e LDG
    # Adicionado na FourthWindow
    cronometro = ObjectProperty(None)

    def __init__(self, text='', **kwargs):
        super(Relogio, self).__init__(**kwargs)
        self.ids.cronometro.text = text


class Arredonda(Button):
    pass


class WindowManager(ScreenManager):
    pass


kv = Builder.load_file(resource_path("my.kv"))


class FlightManager(App):
    title = 'flightPlan'

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.id_voo_atual = None

    def build(self):
        # Tema escuro simples sem depend?ncia de KivyMD
        try:
            Window.clearcolor = (0.08, 0.08, 0.08, 1)
        except Exception:
            pass
        # Ajustes para Android/telas pequenas
        try:
            Window.softinput_mode = 'below_target'
        except Exception:
            pass
        return kv

    def on_start(self):
        # Em desktop, define um tamanho inicial confort?vel; em Android usa a tela inteira.
        if platform not in ('android', 'ios'):
            try:
                Window.size = (1100, 700)
            except Exception:
                pass


if __name__ == "__main__":
    FlightManager().run()
