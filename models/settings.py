from .database import db


class BusinessInfo(db.Model):
    __tablename__ = 'business_info'

    id = db.Column(db.Integer, primary_key=True)
    storeName = db.Column(db.String(150), nullable=False, default='Happy Deli Junco')
    address = db.Column(db.String(255), nullable=True)
    phone = db.Column(db.String(30), nullable=True)
    email = db.Column(db.String(100), nullable=True)
