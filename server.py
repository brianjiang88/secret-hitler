from flask import Flask
from game_state import GameState
from policies import POLICY
from player import Player
from flask import request, session, render_template, redirect, url_for, Blueprint, g
from uuid import uuid4
import logging
import os, secrets

app = Flask(__name__)
app.logger.setLevel(logging.INFO)
app.config["SECRET_KEY"] = os.environ["FLASK_SECRET_KEY"]
lobbies = {}
player_tokens = {}
PAGES_ORIGIN = "https://brianjiang88.github.io"
lobby_routes = Blueprint("lobby", __name__, url_prefix="/lobbies/<lobby_id>")


@app.after_request
def allow_pages_frontend(response):
    if request.headers.get("Origin") == PAGES_ORIGIN:
        response.headers["Access-Control-Allow-Origin"] = PAGES_ORIGIN
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
        response.headers["Vary"] = "Origin"
    return response

@app.get("/")
def home():
    return render_template("home.html")


@app.post("/lobbies")
def create_lobby():
    while True:
        lobby_id = f"{secrets.randbelow(1_000_000):06d}"
        if lobby_id not in lobbies:
            break
    lobbies[lobby_id] = GameState()
    app.logger.info("Lobby created: %s", lobby_id)
    if request.accept_mimetypes.best == "application/json":
        return {"lobby_id": lobby_id}, 201
    return redirect(url_for("lobby.lobby_page", lobby_id=lobby_id), code=303)

@app.get("/admin/lobbies")
def admin_lobbies():
    password = os.environ.get("LOBBY_ADMIN_PASSWORD")
    if not password:
        return {"error": "Not found."}, 404
    auth = request.authorization
    if (not auth or auth.type != "basic" or auth.username != "admin"
            or not secrets.compare_digest((auth.password or "").encode(), password.encode())):
        return {"error": "Admin login required."}, 401, {
            "WWW-Authenticate": 'Basic realm="Lobby administration"',
            "Cache-Control": "no-store",
        }
    rooms = [
        {"code": code, "phase": game.phase.name, "player_count": len(game.players)}
        for code, game in lobbies.copy().items()
    ]
    return {"lobbies": rooms}, 200, {"Cache-Control": "no-store"}


@app.post("/join")
def join_lobby():
    code = request.form.get("code", "").strip()
    if code not in lobbies:
        return render_template("home.html", error="Lobby code not found."), 404
    return redirect(url_for("lobby.lobby_page", lobby_id=code), code=303)

@lobby_routes.url_value_preprocessor
def select_lobby(endpoint, values):
    g.lobby_id = values.pop("lobby_id")
    g.game = lobbies.get(g.lobby_id)


@lobby_routes.before_request
def require_lobby():
    if g.game is None:
        return {"error": "Lobby not found."}, 404


@lobby_routes.get("/")
def lobby_page():
    return render_template("lobby.html", lobby_id=g.lobby_id)


def current_player_id():
    authorization = request.headers.get("Authorization", "")
    if authorization.startswith("Bearer "):
        player_id = player_tokens.get(g.lobby_id, {}).get(authorization[7:])
        return player_id if player_id in g.game.players else None
    player_id = session.get("memberships", {}).get(g.lobby_id)
    if player_id in g.game.players:
        return player_id
    return None


@lobby_routes.get("/players")
def get_players():
    return {
        "players": [{"id": player_id, "name": player.name} for player_id, player in g.game.players.items()]
    }

@lobby_routes.get("/state")
def get_state():
    player_id = current_player_id();
    if player_id is None:
        return {"error": "Join the lobby first."}, 401
    try:
        view = g.game.view_for(player_id)
    except ValueError as ve:
        return {"error": str(ve)}, 400
    return view, 200    

@lobby_routes.post("/players")
def post_players():
    player_id = current_player_id()
    if player_id is not None:
        return {"error": f"Already joined as {player_id}"}, 400
    body = request.get_json()
    if body["name"] != "":
        try:
            name = body["name"].strip()
            player_id = g.game.join_player(Player(name))
            if request.headers.get("Origin") == PAGES_ORIGIN:
                token = secrets.token_urlsafe(32)
                player_tokens.setdefault(g.lobby_id, {})[token] = player_id
                return {"name": name, "token": token}, 201
            session["memberships"] = {**session.get("memberships", {}), g.lobby_id: player_id}
            return {"name": name}, 201
        except ValueError as ve:
            return {"error": str(ve)}, 400

@lobby_routes.post("/start")
def post_start():
    try:
        player_id = current_player_id()
        if player_id is None:
            return {"error": "Join the lobby first."}, 401
        if player_id !=  g.game.host_id(): 
            return {"error": "Player is not the host."}, 403
        g.game.start_game()
    except ValueError as ve:
        return {"error": str(ve)}, 400
    return {"phase": g.game.phase.name}, 200

@lobby_routes.post("/acknowledge")
def post_acknowledge():
    player_id = current_player_id()
    if player_id is None:
        return {"error": "Join the lobby first."}, 401
    try:
        g.game.role_acknowledgement(player_id)
    except ValueError as ve:
        return {"error": str(ve)}, 400
    return {"phase": g.game.phase.name}, 200
        

@lobby_routes.post("/nominate")
def post_nominate():
    player_id = current_player_id()
    if player_id is None:
        return {"error": "Join the lobby first."}, 401
    body = request.get_json()
    if not isinstance(body, dict) or type(body.get("id")) is not int:
        return {"error": "'id' must be a integer player ID."}, 400
    nominee_id = body["id"]
    try:
        g.game.nominate_chancellor(player_id, nominee_id)
    except ValueError as ve:
        return {"error": str(ve)}, 400
    return {"phase": g.game.phase.name}, 200

@lobby_routes.post("/vote")
def post_vote():
    player_id = current_player_id()
    if player_id is None:
        return {"error": "Join the lobby first."}, 401
    body = request.get_json()
    if not isinstance(body, dict) or not isinstance(body.get("vote"), bool):
        return {"error": "'vote' must be a JSON boolean (true or false)."}, 400
    vote = body["vote"]
    try:
        g.game.submit_vote(player_id, vote)
    except ValueError as ve:
        return {"error": str(ve)}, 400
    return {"phase": g.game.phase.name}, 200

@lobby_routes.post("/legislation/draw")
def post_legislation_draw():
    player_id = current_player_id()
    if player_id is None:
        return {"error": "Join the lobby first."}, 401
    try:
        g.game.president_draws(player_id)
    except ValueError as ve:
        return {"error": str(ve)}, 400
    return {"phase": g.game.phase.name}, 200

@lobby_routes.post("/legislation/discard-propose")
def post_legislation_discard_propose():
    player_id = current_player_id()
    if player_id is None:
        return {"error": "Join the lobby first."}, 401
    body = request.get_json()
    card_name = body.get("card") if isinstance(body, dict) else None
    if not isinstance(card_name, str) or card_name not in POLICY.__members__:
        return {"error": "Expected LIBERAL or FASCIST."}, 400
    card = POLICY[card_name]
    try:
        g.game.president_proposes_to_chancellor(player_id, card)
    except ValueError as ve:
        return {"error": str(ve)}, 400
    return {"phase": g.game.phase.name}, 200

@lobby_routes.post("/legislation/enact-policy")
def post_legislation_enact_policy():
    player_id = current_player_id()
    if player_id is None:
        return {"error": "Join the lobby first."}, 401
    body = request.get_json()
    card_name = body.get("card") if isinstance(body, dict) else None
    if not isinstance(card_name, str) or card_name not in POLICY.__members__:
        return {"error": "Expected LIBERAL or FASCIST."}, 400
    card = POLICY[card_name]
    try:
        g.game.chancellor_enacts_policy(player_id, card)
    except ValueError as ve:
        return {"error": str(ve)}, 400
    return {"phase": g.game.phase.name}, 200

@lobby_routes.post("/legislation/request-veto")
def post_legislation_request_veto():
    player_id = current_player_id()
    if player_id is None:
        return {"error": "Join the lobby first."}, 401
    try:
        g.game.chancellor_request_veto(player_id)
    except ValueError as ve:
        return {"error": str(ve)}, 400
    return {"phase": g.game.phase.name}, 200

@lobby_routes.post("/legislation/respond-veto")
def post_legislation_respond_veto():
    player_id = current_player_id()
    if player_id is None:
        return {"error": "Join the lobby first."}, 401
    body = request.get_json()
    if not isinstance(body, dict) or not isinstance(body.get("accept"), bool):
        return {"error": "'accept' must be a JSON boolean (true or false)."}, 400
    accept = body["accept"]
    try:
        g.game.president_respond_veto(player_id, accept)
    except ValueError as ve:
        return {"error": str(ve)}, 400
    return {"phase": g.game.phase.name}, 200

@lobby_routes.post("/executive/peek")
def post_executive_peek():
    player_id = current_player_id()
    if player_id is None:
        return {"error": "Join the lobby first."}, 401
    try:
        cards = g.game.presidential_peek(player_id)
    except ValueError as ve:
        return {"error": str(ve)}, 400
    return {"phase": g.game.phase.name, "cards": [card.name for card in cards]}, 200

@lobby_routes.post("/executive/investigate")
def post_executive_investigate():
    player_id = current_player_id()
    if player_id is None:
        return {"error": "Join the lobby first."}, 401
    body = request.get_json()
    if not isinstance(body, dict) or type(body.get("id")) is not int:
        return {"error": "'id' must be a integer player ID."}, 400
    target_id = body["id"]
    try:
        party = g.game.presidential_investigate(player_id, target_id)
    except ValueError as ve:
        return {"error": str(ve)}, 400
    return {"phase": g.game.phase.name, "party": party.name}, 200

@lobby_routes.post("/executive/special-election")
def post_executive_special_election():
    player_id = current_player_id()
    if player_id is None:
        return {"error": "Join the lobby first."}, 401
    body = request.get_json()
    if not isinstance(body, dict) or type(body.get("id")) is not int:
        return {"error": "'id' must be a integer player ID."}, 400
    target_id = body["id"]
    try:
        g.game.presidential_special_election(player_id, target_id)
    except ValueError as ve:
        return {"error": str(ve)}, 400
    return {"phase": g.game.phase.name}, 200

@lobby_routes.post("/executive/execute")
def post_executive_execute():
    player_id = current_player_id()
    if player_id is None:
        return {"error": "Join the lobby first."}, 401
    body = request.get_json()
    if not isinstance(body, dict) or type(body.get("id")) is not int:
        return {"error": "'id' must be a integer player ID."}, 400
    target_id = body["id"]
    try:
        g.game.presidential_execute(player_id, target_id)
    except ValueError as ve:
        return {"error": str(ve)}, 400
    return {"phase": g.game.phase.name}, 200


app.register_blueprint(lobby_routes)
