import os
from datetime import UTC, datetime

from flask import Flask, jsonify, request
from flask_migrate import Migrate
from marshmallow import ValidationError
from sqlalchemy import or_, text

from models import CategoryModel, RecordModel, UserModel, db
from schemas import (
    CategoryCreateSchema,
    CategoryDTOSchema,
    CategoryQuerySchema,
    RecordCreateSchema,
    RecordDTOSchema,
    RecordFilterQuerySchema,
    UserCreateSchema,
    UserDTOSchema,
)

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://expense_user:expense_pass@localhost:5432/expense_db",
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)
migrate = Migrate(app, db)

user_create_schema = UserCreateSchema()
user_dto_schema = UserDTOSchema()
users_dto_schema = UserDTOSchema(many=True)

category_create_schema = CategoryCreateSchema()
category_query_schema = CategoryQuerySchema()
category_dto_schema = CategoryDTOSchema()
categories_dto_schema = CategoryDTOSchema(many=True)

record_create_schema = RecordCreateSchema()
record_filter_schema = RecordFilterQuerySchema()
record_dto_schema = RecordDTOSchema()
records_dto_schema = RecordDTOSchema(many=True)

@app.route("/healthz/live", methods=["GET"])
def liveness_check():
    return jsonify(
        {
            "status": "alive",
            "timestamp": datetime.now(UTC).isoformat(),
        }
    ), 200

@app.route("/healthz/ready", methods=["GET"])
def readiness_check():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify(
            {
                "status": "ready",
                "database": "postgresql",
                "timestamp": datetime.now(UTC).isoformat(),
            }
        ), 200
    except Exception as exc:
        return jsonify(
            {
                "status": "unavailable",
                "database": "postgresql",
                "error": str(exc),
            }
        ), 503

@app.route("/users", methods=["GET"])
def get_users():
    users = UserModel.query.order_by(UserModel.id).all()
    return jsonify(users_dto_schema.dump(users)), 200

@app.route("/user/<int:user_id>", methods=["GET"])
def get_user(user_id: int):
    user = db.session.get(UserModel, user_id)
    if not user:
        return jsonify({"error": "not_found", "message": f"User {user_id} not found"}), 404
    return jsonify(user_dto_schema.dump(user)), 200

@app.route("/user", methods=["POST"])
def create_user():
    payload = request.get_json(silent=True) or {}
    try:
        data = user_create_schema.load(payload)
    except ValidationError as err:
        return jsonify({"error": "invalid_request", "errors": err.messages}), 400

    user = UserModel(name=data["name"].strip())
    db.session.add(user)
    db.session.commit()
    return jsonify(user_dto_schema.dump(user)), 201

@app.route("/user/<int:user_id>", methods=["DELETE"])
def delete_user(user_id: int):
    user = db.session.get(UserModel, user_id)
    if not user:
        return jsonify({"error": "not_found", "message": f"User {user_id} not found"}), 404
    db.session.delete(user)
    db.session.commit()
    return "", 204

@app.route("/category", methods=["GET"])
def get_categories():
    try:
        query_params = category_query_schema.load(request.args)
    except ValidationError as err:
        return jsonify({"error": "invalid_request", "errors": err.messages}), 400

    user_id = query_params.get("user_id")
    if user_id is None:
        categories = (
            CategoryModel.query.filter(CategoryModel.user_id.is_(None))
            .order_by(CategoryModel.id)
            .all()
        )
    else:
        if not db.session.get(UserModel, user_id):
            return jsonify({"error": "not_found", "message": f"User {user_id} not found"}), 404
        categories = (
            CategoryModel.query.filter(
                or_(CategoryModel.user_id.is_(None), CategoryModel.user_id == user_id)
            )
            .order_by(CategoryModel.id)
            .all()
        )

    return jsonify(categories_dto_schema.dump(categories)), 200

@app.route("/category", methods=["POST"])
def create_category():
    payload = request.get_json(silent=True) or {}
    try:
        data = category_create_schema.load(payload)
    except ValidationError as err:
        return jsonify({"error": "invalid_request", "errors": err.messages}), 400

    user_id = data.get("user_id")
    if user_id is not None and not db.session.get(UserModel, user_id):
        return jsonify(
            {"error": "not_found", "message": f"User {user_id} does not exist"}
        ), 404

    category = CategoryModel(name=data["name"].strip(), user_id=user_id)
    db.session.add(category)
    db.session.commit()
    return jsonify(category_dto_schema.dump(category)), 201

@app.route("/category/<int:category_id>", methods=["DELETE"])
def delete_category(category_id: int):
    category = db.session.get(CategoryModel, category_id)
    if not category:
        return jsonify(
            {"error": "not_found", "message": f"Category {category_id} not found"}
        ), 404
    db.session.delete(category)
    db.session.commit()
    return "", 204

@app.route("/record", methods=["POST"])
def create_record():
    payload = request.get_json(silent=True) or {}
    try:
        data = record_create_schema.load(payload)
    except ValidationError as err:
        return jsonify({"error": "invalid_request", "errors": err.messages}), 400

    user = db.session.get(UserModel, data["user_id"])
    if not user:
        return jsonify(
            {"error": "not_found", "message": f"User {data['user_id']} does not exist"}
        ), 404

    category = db.session.get(CategoryModel, data["category_id"])
    if not category:
        return jsonify(
            {
                "error": "not_found",
                "message": f"Category {data['category_id']} does not exist",
            }
        ), 404

    if category.user_id is not None and category.user_id != user.id:
        return jsonify(
            {
                "error": "forbidden_category",
                "message": "Personal category belongs to another user",
            }
        ), 403

    record = RecordModel(
        user_id=user.id,
        category_id=category.id,
        amount=data["amount"],
    )
    db.session.add(record)
    db.session.commit()
    return jsonify(record_dto_schema.dump(record)), 201

@app.route("/record/<int:record_id>", methods=["GET"])
def get_record(record_id: int):
    record = db.session.get(RecordModel, record_id)
    if not record:
        return jsonify(
            {"error": "not_found", "message": f"Record {record_id} not found"}
        ), 404
    return jsonify(record_dto_schema.dump(record)), 200

@app.route("/record/<int:record_id>", methods=["DELETE"])
def delete_record(record_id: int):
    record = db.session.get(RecordModel, record_id)
    if not record:
        return jsonify(
            {"error": "not_found", "message": f"Record {record_id} not found"}
        ), 404
    db.session.delete(record)
    db.session.commit()
    return "", 204

@app.route("/record", methods=["GET"])
def filter_records():
    if "user_id" not in request.args and "category_id" not in request.args:
        return jsonify(
            {
                "error": "invalid_request",
                "message": (
                    "At least one query parameter ('user_id' or 'category_id') "
                    "is required for filtration"
                ),
            }
        ), 400

    try:
        query_params = record_filter_schema.load(request.args)
    except ValidationError as err:
        return jsonify({"error": "invalid_request", "errors": err.messages}), 400

    query = RecordModel.query
    if "user_id" in query_params:
        query = query.filter_by(user_id=query_params["user_id"])
    if "category_id" in query_params:
        query = query.filter_by(category_id=query_params["category_id"])

    records = query.order_by(RecordModel.id).all()
    return jsonify(records_dto_schema.dump(records)), 200

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)