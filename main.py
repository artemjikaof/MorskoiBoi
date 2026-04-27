import pygame
import random
import whisper
import sounddevice as sd

SIZE = 10
CELL = 40
MARGIN = 40
GAP = 60

WIDTH = MARGIN*2 + SIZE*CELL*2 + GAP
HEIGHT = MARGIN*2 + SIZE*CELL + 100

pygame.init()
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("Морской бой")

font = pygame.font.SysFont(None, 26)
big_font = pygame.font.SysFont(None, 36)

model = whisper.load_model("base")

# ===== поля =====
player_board = [["~"]*SIZE for _ in range(SIZE)]
enemy_board = [["~"]*SIZE for _ in range(SIZE)]
ai_targets = []     # клетки для добивания
ai_shots = set()    # куда уже стрелял
player_hits = set()

# корабли как список списков
enemy_ships = []
enemy_hits = set()

player_turn = True
ai_pending = False
ai_time = 0
AI_DELAY = 2000  # 2 секунды (в миллисекундах)
#конец игры
game_over = False
winner = ""
# ===== генерация кораблей =====
ship_sizes = [4,3,3,2,2,2,1,1,1,1]

def can_place(board, x, y, size, horizontal):
    for i in range(size):
        nx = x + (i if not horizontal else 0)
        ny = y + (i if horizontal else 0)

        if nx >= SIZE or ny >= SIZE:
            return False

        for dx in [-1,0,1]:
            for dy in [-1,0,1]:
                cx, cy = nx+dx, ny+dy
                if 0 <= cx < SIZE and 0 <= cy < SIZE:
                    if board[cx][cy] == "S":
                        return False
    return True

def place_all_ships():
    board = [["~"]*SIZE for _ in range(SIZE)]
    ships = []

    for size in ship_sizes:
        while True:
            x = random.randint(0,9)
            y = random.randint(0,9)
            horizontal = random.choice([True, False])

            if can_place(board, x, y, size, horizontal):
                ship = []
                for i in range(size):
                    nx = x + (i if not horizontal else 0)
                    ny = y + (i if horizontal else 0)
                    board[nx][ny] = "S"
                    ship.append((nx, ny))
                ships.append(ship)
                break

    return ships

enemy_ships = place_all_ships()
player_ships = place_all_ships()
for ship in player_ships:
    for (x, y) in ship:
        player_board[x][y] = "S"

# ===== запись =====
def record_audio():
    duration = 2
    fs = 16000
    rec = sd.rec(int(duration*fs), samplerate=fs, channels=1)
    sd.wait()
    return rec.flatten()

# ===== текст → координата =====
def text_to_coord(text):
    text = text.lower().strip()

    # удаляем ВСЮ пунктуацию
    import re
    text = re.sub(r"[^a-z0-9\s]", "", text)

    letters = {
        "a":"A","b":"B","beat":"B","c":"C","see":"C",
        "d":"D","e":"E","f":"F","g":"G",
        "h":"H","i":"I","eye":"I","y":"I",
        "j":"J"
    }

    numbers = {
        "one":"1","won":"1",
        "two":"2","too":"2","to":"2",
        "three":"3","four":"4","for":"4",
        "five":"5","six":"6","seven":"7",
        "eight":"8","nine":"9","ten":"10",
        "them":"10","then":"10"
    }

    words = text.replace("-", " ").split()

    letter, number = None, None

    for w in words:
        if not letter and w in letters:
            letter = letters[w]
        if not number and w in numbers:
            number = numbers[w]

    if letter and number:
        return letter + number

    text = text.replace(" ", "")
    if len(text) >= 2:
        l = text[0].upper()
        n = text[1:]
        if 'A' <= l <= 'J' and n.isdigit():
            return l+n

    return None

# ===== парсинг =====
def parse(coord):
    if not coord:
        return None

    letter = coord[0]
    number = coord[1:]

    if letter < 'A' or letter > 'J':
        return None

    if not number.isdigit():
        return None

    row = int(number)-1
    col = ord(letter)-ord('A')

    if row < 0 or row >= SIZE:
        return None

    return row, col

# ===== проверка корабля =====
def check_ship_killed(ship):
    for cell in ship:
        if cell not in enemy_hits:
            return False
    return True

def check_player_ship_killed(ship):
    for cell in ship:
        if cell not in player_hits:
            return False
    return True
def mark_around(board, ship):
    for (x,y) in ship:
        for dx in [-1,0,1]:
            for dy in [-1,0,1]:
                nx, ny = x+dx, y+dy
                if 0 <= nx < SIZE and 0 <= ny < SIZE:
                    if board[nx][ny] == "~":
                        board[nx][ny] = "O"

# ===== ход игрока =====
message = "Нажми кнопку и говори"

def player_shoot():
    global message
    global game_over, winner
    audio = record_audio()
    result = model.transcribe(audio, fp16=False, language="en", temperature=0)
    raw = result["text"].strip()
    print("RAW:", raw)

    coord = text_to_coord(raw)
    parsed = parse(coord)

    if not parsed:
        message = "Ошибка координаты"
        return True   #не отдаём ход

    r, c = parsed

    if enemy_board[r][c] != "~":
        message = "Уже стрелял"
        return True   #не отдаём ход

    for ship in enemy_ships:
        if (r, c) in ship:
            enemy_board[r][c] = "X"
            enemy_hits.add((r, c))

            if check_ship_killed(ship):
                mark_around(enemy_board, ship)
                message = f"{coord} УБИЛ!"
            else:
                message = f"{coord} РАНИЛ!"

            return True   # попал

    enemy_board[r][c] = "O"
    message = f"{coord} МИМО"
    if check_win(enemy_ships, enemy_hits):
        game_over = True
        winner = "Игрок победил!"
    return False  # промах
# ===== ИИ =====
def ai_shoot():
    global game_over, winner
    global message

    # TARGET режим
    while ai_targets:
        r, c = ai_targets.pop(0)

        if (r, c) in ai_shots:
            continue

        ai_shots.add((r, c))

        if player_board[r][c] == "S":
            player_board[r][c] = "X"
            player_hits.add((r, c))
            if check_win(player_ships, player_hits):
                game_over = True
                winner = "ИИ победил!"

            # ищем корабль
            for ship in player_ships:
                if (r, c) in ship:

                    if check_player_ship_killed(ship):
                        mark_around(player_board, ship)
                        ai_targets.clear()  # очистить цели
                        message = "ИИ УБИЛ КОРАБЛЬ!"
                    else:
                        message = "ИИ РАНИЛ!"

                        # добавляем соседей только если НЕ убил
                        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                            nr, nc = r + dr, c + dc
                            if 0 <= nr < SIZE and 0 <= nc < SIZE:
                                if (nr, nc) not in ai_shots:
                                    ai_targets.append((nr, nc))

                    break

            return True

        else:
            player_board[r][c] = "O"
            message = "ИИ МИМО"
            return False

    # HUNT режим
    while True:
        r = random.randint(0,9)
        c = random.randint(0,9)

        if (r + c) % 2 != 0:
            continue

        if (r, c) in ai_shots:
            continue

        ai_shots.add((r, c))

        if player_board[r][c] == "S":
            player_board[r][c] = "X"
            player_hits.add((r, c))
            if check_win(player_ships, player_hits):
                game_over = True
                winner = "ИИ победил!"

            for ship in player_ships:
                if (r, c) in ship:

                    if check_player_ship_killed(ship):
                        mark_around(player_board, ship)
                        ai_targets.clear()
                        message = "ИИ УБИЛ КОРАБЛЬ!"
                    else:
                        message = "ИИ РАНИЛ!"

                        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                            nr, nc = r + dr, c + dc
                            if 0 <= nr < SIZE and 0 <= nc < SIZE:
                                if (nr, nc) not in ai_shots:
                                    ai_targets.append((nr, nc))

                    break

            return True
        else:
            player_board[r][c] = "O"
            message = "ИИ МИМО"
            return False

    # ===== режим поиска (HUNT) =====
    while True:
        r = random.randint(0,9)
        c = random.randint(0,9)

        # шахматная логика
        if (r + c) % 2 != 0:
            continue

        if (r, c) in ai_shots:
            continue

        ai_shots.add((r, c))

        if player_board[r][c] == "S":
            player_board[r][c] = "X"
            message = "ИИ нашёл корабль!"

            # добавляем соседей
            for dr, dc in [(-1,0),(1,0),(0,-1),(0,1)]:
                nr, nc = r+dr, c+dc
                if 0 <= nr < SIZE and 0 <= nc < SIZE:
                    if (nr, nc) not in ai_shots:
                        ai_targets.append((nr, nc))

            return

        else:
            player_board[r][c] = "O"
            message = "ИИ мимо"
            return
# ==== проверка победы =====
def check_win(ships, hits):
    for ship in ships:
        for cell in ship:
            if cell not in hits:
                return False
    return True

# ===== рисование =====
def draw_board(board, offset):
    for i in range(SIZE):
        for j in range(SIZE):
            x = offset + j*CELL
            y = MARGIN + i*CELL

            rect = pygame.Rect(x,y,CELL,CELL)

            val = board[i][j]
            color = (0,100,200)
            if val=="X": color=(200,0,0)
            if val=="O": color=(200,200,200)

            pygame.draw.rect(screen,color,rect)
            pygame.draw.rect(screen,(0,0,0),rect,1)

def draw_labels(offset):
    for j in range(SIZE):
        letter = chr(ord('A')+j)
        screen.blit(font.render(letter,True,(0,0,0)), (offset+j*CELL+10,10))

    for i in range(SIZE):
        screen.blit(font.render(str(i+1),True,(0,0,0)), (offset-25, MARGIN+i*CELL+10))

# ===== UI =====
button = pygame.Rect(WIDTH//2-100, HEIGHT-60, 200, 40)

running=True
while running:
    screen.fill((255,255,255))

    draw_board(player_board, MARGIN)
    draw_board(enemy_board, MARGIN + SIZE*CELL + GAP)

    draw_labels(MARGIN)
    draw_labels(MARGIN + SIZE*CELL + GAP)

    pygame.draw.rect(screen,(0,200,0),button)
    screen.blit(big_font.render("Говорить",True,(0,0,0)), (button.x+30,button.y+5))

    screen.blit(font.render(message,True,(0,0,0)), (20,HEIGHT-90))
    if game_over:
        overlay = pygame.Surface((WIDTH, HEIGHT))
        overlay.set_alpha(200)
        overlay.fill((0, 0, 0))
        screen.blit(overlay, (0, 0))

        text = big_font.render(winner, True, (255, 255, 255))
        screen.blit(text, (WIDTH // 2 - 120, HEIGHT // 2 - 20))
    # ===== ход ИИ с задержкой =====
    if ai_pending:
        now = pygame.time.get_ticks()

        if now - ai_time >= AI_DELAY:
            hit = ai_shoot()

            if hit:
                # ИИ продолжает стрелять
                ai_time = pygame.time.get_ticks()
            else:
                # передаём ход игроку
                ai_pending = False
                player_turn = True

    pygame.display.flip()

    for event in pygame.event.get():
        if event.type==pygame.QUIT:
            running=False

        if event.type == pygame.MOUSEBUTTONDOWN:
            if button.collidepoint(event.pos) and player_turn and not game_over:

                hit = player_shoot()

                if hit:
                    # остаётся ход игрока
                    player_turn = True
                else:
                    # передаём ход ИИ С ЗАДЕРЖКОЙ
                    player_turn = False
                    ai_pending = True
                    ai_time = pygame.time.get_ticks()

pygame.quit()