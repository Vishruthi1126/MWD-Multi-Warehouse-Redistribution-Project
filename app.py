"""
Enhanced Multi-Warehouse Demand Redistribution System
Fully Dynamic with Complete CRUD Operations

Features:
- Dynamic user registration with email verification simulation
- Complete product CRUD (Create, Read, Update, Delete)
- Dynamic warehouse management
- Real-time inventory updates
- Order management system
- User profile management
- Advanced search and filtering
- Data validation and error handling

Installation:
1. pip install flask flask-sqlalchemy flask-login email-validator
2. python app.py
3. Access: http://localhost:5000

Default Admin: admin/adminpass (for initial setup)
"""

import os
import re
from datetime import datetime, timedelta
from functools import wraps

from flask import Flask, render_template, redirect, url_for, request, flash, session, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, login_user, logout_user, login_required, current_user, UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

# Configuration
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, 'mwd_dynamic.db')

app = Flask(__name__)
app.config['SECRET_KEY'] = 'dynamic-secret-key-change-in-production'
app.config['SQLALCHEMY_DATABASE_URI'] = f"sqlite:///{DB_PATH}"
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Please log in to access this page.'
login_manager.login_message_category = 'info'

# Add datetime to all templates
@app.context_processor
def utility_processor():
    return dict(datetime=datetime)

# ==================== MODELS ====================

class User(db.Model, UserMixin):
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120))
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(150), unique=True, index=True)
    phone = db.Column(db.String(30))
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(30), nullable=False, default='Buyer')
    is_active = db.Column(db.Boolean, default=True)
    is_verified = db.Column(db.Boolean, default=False)
    address = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_login = db.Column(db.DateTime)

    # Relationships
    products = db.relationship('Product', backref='seller', lazy='dynamic', foreign_keys='Product.seller_id')
    orders = db.relationship('Order', backref='buyer', lazy='dynamic', foreign_keys='Order.buyer_id')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def update_last_login(self):
        self.last_login = datetime.utcnow()
        db.session.commit()

    def __repr__(self):
        return f'<User {self.username}>'


class Warehouse(db.Model):
    __tablename__ = 'warehouses'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    code = db.Column(db.String(20), unique=True)
    capacity = db.Column(db.Integer, default=1000)
    location = db.Column(db.String(255))
    address = db.Column(db.Text)
    manager_name = db.Column(db.String(120))
    contact_phone = db.Column(db.String(30))
    contact_email = db.Column(db.String(150))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    inventories = db.relationship('Inventory', backref='warehouse', lazy='dynamic', cascade='all, delete-orphan')
    orders = db.relationship('Order', backref='warehouse', lazy='dynamic')

    @property
    def total_stock(self):
        return sum([inv.quantity for inv in self.inventories.all()])
    
    @property
    def utilization(self):
        total = self.total_stock
        return min(100, round((total / self.capacity) * 100, 1)) if self.capacity > 0 else 0

    def __repr__(self):
        return f'<Warehouse {self.name}>'


class Product(db.Model):
    __tablename__ = 'products'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False, index=True)
    description = db.Column(db.Text)
    price = db.Column(db.Float, nullable=False, default=0.0)
    cost_price = db.Column(db.Float, default=0.0)
    sku = db.Column(db.String(80), unique=True, index=True)
    barcode = db.Column(db.String(100))
    category = db.Column(db.String(100))
    brand = db.Column(db.String(100))
    weight = db.Column(db.Float)
    dimensions = db.Column(db.String(100))
    reorder_level = db.Column(db.Integer, default=50)
    seller_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    inventories = db.relationship('Inventory', backref='product', lazy='dynamic', cascade='all, delete-orphan')
    order_items = db.relationship('OrderItem', backref='product', lazy='dynamic')

    @property
    def total_stock(self):
        return sum([inv.quantity for inv in self.inventories.all()])
    
    @property
    def stock_value(self):
        return self.total_stock * self.price

    def __repr__(self):
        return f'<Product {self.name}>'


class Inventory(db.Model):
    __tablename__ = 'inventory'
    
    id = db.Column(db.Integer, primary_key=True)
    warehouse_id = db.Column(db.Integer, db.ForeignKey('warehouses.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False)
    quantity = db.Column(db.Integer, default=0)
    reserved_quantity = db.Column(db.Integer, default=0)
    min_stock_level = db.Column(db.Integer, default=10)
    max_stock_level = db.Column(db.Integer, default=500)
    last_updated = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_restocked = db.Column(db.DateTime)

    __table_args__ = (db.UniqueConstraint('warehouse_id', 'product_id', name='_warehouse_product_uc'),)

    @property
    def available_quantity(self):
        return max(0, self.quantity - self.reserved_quantity)
    
    @property
    def needs_restock(self):
        return self.quantity <= self.min_stock_level

    def __repr__(self):
        return f'<Inventory W{self.warehouse_id} P{self.product_id}: {self.quantity}>'


class Order(db.Model):
    __tablename__ = 'orders'
    
    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(50), unique=True, index=True)
    buyer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey('warehouses.id'))
    total_amount = db.Column(db.Float, default=0.0)
    tax_amount = db.Column(db.Float, default=0.0)
    shipping_cost = db.Column(db.Float, default=0.0)
    discount_amount = db.Column(db.Float, default=0.0)
    final_amount = db.Column(db.Float, default=0.0)
    status = db.Column(db.String(50), default='Pending')  # Pending, Processing, Shipped, Delivered, Cancelled
    payment_status = db.Column(db.String(50), default='Pending')  # Pending, Paid, Failed, Refunded
    payment_method = db.Column(db.String(50))
    shipping_address = db.Column(db.Text)
    tracking_number = db.Column(db.String(100))
    notes = db.Column(db.Text)
    cancelled_reason = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    shipped_at = db.Column(db.DateTime)
    delivered_at = db.Column(db.DateTime)

    # Relationships
    items = db.relationship('OrderItem', backref='order', lazy='dynamic', cascade='all, delete-orphan')

    def generate_order_number(self):
        """Generate unique order number"""
        timestamp = datetime.utcnow().strftime('%Y%m%d%H%M%S')
        import random
        random_part = random.randint(1000, 9999)
        self.order_number = f"ORD-{timestamp}-{random_part}"

    def calculate_totals(self):
        """Calculate order totals"""
        self.total_amount = sum([item.quantity * item.price for item in self.items.all()])
        self.tax_amount = self.total_amount * 0.1  # 10% tax
        self.final_amount = self.total_amount + self.tax_amount + self.shipping_cost - self.discount_amount

    def __repr__(self):
        return f'<Order {self.order_number}>'


class OrderItem(db.Model):
    __tablename__ = 'order_items'
    
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False)
    quantity = db.Column(db.Integer, default=1)
    price = db.Column(db.Float, default=0.0)
    discount = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def subtotal(self):
        return (self.quantity * self.price) - self.discount

    def __repr__(self):
        return f'<OrderItem O{self.order_id} P{self.product_id}>'


class Notification(db.Model):
    __tablename__ = 'notifications'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))  # None = system-wide
    title = db.Column(db.String(200))
    text = db.Column(db.Text)
    level = db.Column(db.String(20), default='info')  # info, warning, danger, success
    category = db.Column(db.String(50))  # order, inventory, system, etc.
    link = db.Column(db.String(255))
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<Notification {self.id}>'


class AuditLog(db.Model):
    __tablename__ = 'audit_logs'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    action = db.Column(db.String(100))
    entity_type = db.Column(db.String(50))
    entity_id = db.Column(db.Integer)
    old_value = db.Column(db.Text)
    new_value = db.Column(db.Text)
    ip_address = db.Column(db.String(45))
    user_agent = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<AuditLog {self.action}>'


# ==================== AUTH ====================

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


def role_required(*roles):
    """Decorator to require specific user roles"""
    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                return login_manager.unauthorized()
            if current_user.role not in roles:
                flash("You don't have permission to access this page.", "danger")
                return redirect(url_for('index'))
            if not current_user.is_active:
                flash("Your account has been deactivated. Please contact support.", "warning")
                logout_user()
                return redirect(url_for('login'))
            return f(*args, **kwargs)
        return wrapped
    return decorator


# ==================== UTILITIES ====================

def validate_email(email):
    """Validate email format"""
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return re.match(pattern, email) is not None


def validate_phone(phone):
    """Validate phone format"""
    pattern = r'^\+?1?\d{9,15}$'
    return re.match(pattern, phone.replace(' ', '').replace('-', '')) is not None


def generate_sku():
    """Generate unique SKU"""
    import random
    import string
    while True:
        sku = ''.join(random.choices(string.ascii_uppercase + string.digits, k=10))
        if not Product.query.filter_by(sku=sku).first():
            return sku


def generate_warehouse_code():
    """Generate unique warehouse code"""
    import random
    import string
    while True:
        code = 'WH-' + ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
        if not Warehouse.query.filter_by(code=code).first():
            return code


def get_cart():
    """Get cart from session"""
    return session.get('cart', {})


def save_cart(cart):
    """Save cart to session"""
    session['cart'] = cart
    session.modified = True


def clear_cart():
    """Clear cart from session"""
    session.pop('cart', None)
    session.modified = True


def calculate_cart_total():
    """Calculate cart total"""
    cart = get_cart()
    total = 0
    for pid_str, qty in cart.items():
        product = Product.query.get(int(pid_str))
        if product:
            total += product.price * qty
    return total


def simple_demand_forecast(product_id, days=7):
    """Simple demand forecasting based on historical orders"""
    since = datetime.utcnow() - timedelta(days=30)
    items = OrderItem.query.join(Order).filter(
        OrderItem.product_id == product_id,
        Order.created_at >= since,
        Order.status != 'Cancelled'
    ).all()
    
    total_qty = sum([item.quantity for item in items])
    avg_daily = total_qty / 30.0
    forecast = avg_daily * days
    return max(0, round(forecast, 2))


def create_notification(title, text, level='info', user_id=None, category=None, link=None):
    """Create a notification"""
    notif = Notification(
        title=title,
        text=text,
        level=level,
        user_id=user_id,
        category=category,
        link=link
    )
    db.session.add(notif)
    db.session.commit()
    return notif


def log_action(action, entity_type=None, entity_id=None, old_value=None, new_value=None):
    """Log user action"""
    log = AuditLog(
        user_id=current_user.id if current_user.is_authenticated else None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        old_value=str(old_value) if old_value else None,
        new_value=str(new_value) if new_value else None,
        ip_address=request.remote_addr,
        user_agent=request.user_agent.string[:255]
    )
    db.session.add(log)
    db.session.commit()


# ==================== SEED DATA ====================

def create_initial_admin():
    """Create initial admin user if none exists"""
    if not User.query.filter_by(role='Admin').first():
        admin = User(
            full_name="System Administrator",
            username="admin",
            email="admin@mwd.local",
            role="Admin",
            is_active=True,
            is_verified=True
        )
        admin.set_password("adminpass")
        db.session.add(admin)
        db.session.commit()
        print("✓ Created default admin user (admin/adminpass)")
        return admin
    return None


def create_sample_data():
    """Create sample data for testing"""
    if Product.query.count() > 0:
        return  # Data already exists
    
    # Create admin if doesn't exist
    admin = User.query.filter_by(username='admin').first()
    if not admin:
        admin = create_initial_admin()
    
    # Create sample users
    seller = User(
        full_name="Sample Seller",
        username="seller",
        email="seller@mwd.local",
        role="Seller",
        is_active=True,
        is_verified=True
    )
    seller.set_password("sellerpass")
    
    buyer = User(
        full_name="Sample Buyer",
        username="buyer",
        email="buyer@mwd.local",
        role="Buyer",
        is_active=True,
        is_verified=True
    )
    buyer.set_password("buyerpass")
    
    staff = User(
        full_name="Sample Staff",
        username="staff",
        email="staff@mwd.local",
        role="Staff",
        is_active=True,
        is_verified=True
    )
    staff.set_password("staffpass")
    
    db.session.add_all([seller, buyer, staff])
    db.session.commit()
    
    # Create warehouses
    warehouses_data = [
        {
            'name': 'North Warehouse',
            'code': 'WH-NORTH',
            'capacity': 2000,
            'location': 'City North',
            'address': '123 North Street, City, State 12345',
            'manager_name': 'John Manager',
            'contact_phone': '+1234567890',
            'contact_email': 'north@warehouse.com'
        },
        {
            'name': 'South Warehouse',
            'code': 'WH-SOUTH',
            'capacity': 1500,
            'location': 'City South',
            'address': '456 South Avenue, City, State 12345',
            'manager_name': 'Jane Manager',
            'contact_phone': '+1234567891',
            'contact_email': 'south@warehouse.com'
        },
        {
            'name': 'East Warehouse',
            'code': 'WH-EAST',
            'capacity': 1800,
            'location': 'City East',
            'address': '789 East Road, City, State 12345',
            'manager_name': 'Bob Manager',
            'contact_phone': '+1234567892',
            'contact_email': 'east@warehouse.com'
        }
    ]
    
    warehouses = []
    for wh_data in warehouses_data:
        wh = Warehouse(**wh_data)
        warehouses.append(wh)
        db.session.add(wh)
    
    db.session.commit()
    
    # Create products
    products_data = [
        {
            'name': 'Rice 5kg',
            'description': 'Premium Basmati Rice - Long grain, aromatic, perfect for everyday meals',
            'price': 6.50,
            'cost_price': 4.00,
            'category': 'Grains',
            'brand': 'Premium Foods',
            'weight': 5.0,
            'reorder_level': 50
        },
        {
            'name': 'Sugar 1kg',
            'description': 'Refined White Sugar - Pure and sweet',
            'price': 1.20,
            'cost_price': 0.80,
            'category': 'Sweeteners',
            'brand': 'Sweet Life',
            'weight': 1.0,
            'reorder_level': 100
        },
        {
            'name': 'Milk 1L',
            'description': 'Fresh Toned Milk - Rich in calcium and vitamins',
            'price': 0.80,
            'cost_price': 0.50,
            'category': 'Dairy',
            'brand': 'Fresh Farms',
            'weight': 1.0,
            'reorder_level': 200
        },
        {
            'name': 'Cooking Oil 1L',
            'description': 'Sunflower Oil - Light and healthy for cooking',
            'price': 3.50,
            'cost_price': 2.20,
            'category': 'Oils',
            'brand': 'Golden Oil',
            'weight': 1.0,
            'reorder_level': 75
        },
        {
            'name': 'Wheat Flour 2kg',
            'description': 'Whole Wheat Flour - Perfect for baking and cooking',
            'price': 4.00,
            'cost_price': 2.50,
            'category': 'Grains',
            'brand': 'Mill Fresh',
            'weight': 2.0,
            'reorder_level': 60
        },
        {
            'name': 'Tea 250g',
            'description': 'Premium Black Tea - Rich flavor and aroma',
            'price': 2.50,
            'cost_price': 1.50,
            'category': 'Beverages',
            'brand': 'Tea Garden',
            'weight': 0.25,
            'reorder_level': 80
        }
    ]
    
    products = []
    for prod_data in products_data:
        prod = Product(
            **prod_data,
            sku=generate_sku(),
            seller_id=seller.id
        )
        products.append(prod)
        db.session.add(prod)
    
    db.session.commit()
    
    # Create inventory for each product in each warehouse
    import random
    for product in products:
        for warehouse in warehouses:
            qty = random.randint(100, 500)
            inv = Inventory(
                warehouse_id=warehouse.id,
                product_id=product.id,
                quantity=qty,
                min_stock_level=product.reorder_level,
                max_stock_level=1000
            )
            db.session.add(inv)
    
    db.session.commit()
    
    # Create initial notification
    create_notification(
        title="Welcome to MWD System",
        text="System initialized successfully with sample data. Default admin credentials: admin/adminpass",
        level='success',
        category='system'
    )
    
    print("✓ Sample data created successfully")


# ==================== ROUTES - PUBLIC ====================

@app.route('/')
def index():
    """Home page"""
    if current_user.is_authenticated:
        if current_user.role == 'Buyer':
            return redirect(url_for('buyer_dashboard'))
        elif current_user.role == 'Seller':
            return redirect(url_for('seller_dashboard'))
        elif current_user.role == 'Admin':
            return redirect(url_for('admin_dashboard'))
        elif current_user.role == 'Staff':
            return redirect(url_for('staff_dashboard'))
    
    # Show featured products
    featured_products = Product.query.filter_by(is_active=True).limit(6).all()
    total_products = Product.query.filter_by(is_active=True).count()
    total_warehouses = Warehouse.query.filter_by(is_active=True).count()
    
    return render_template('index.html', 
                         featured_products=featured_products,
                         total_products=total_products,
                         total_warehouses=total_warehouses)


@app.route('/register', methods=['GET', 'POST'])
def register():
    """User registration"""
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        # Get form data
        full_name = request.form.get('full_name', '').strip()
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        phone = request.form.get('phone', '').strip()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')
        role = request.form.get('role', 'Buyer')
        address = request.form.get('address', '').strip()
        
        # Validation
        errors = []
        
        if not username or len(username) < 3:
            errors.append("Username must be at least 3 characters long.")
        
        if not password or len(password) < 6:
            errors.append("Password must be at least 6 characters long.")
        
        if password != confirm_password:
            errors.append("Passwords do not match.")
        
        if email and not validate_email(email):
            errors.append("Invalid email format.")
        
        if phone and not validate_phone(phone):
            errors.append("Invalid phone format.")
        
        # Check if username exists
        if User.query.filter_by(username=username).first():
            errors.append("Username already taken.")
        
        # Check if email exists
        if email and User.query.filter_by(email=email).first():
            errors.append("Email already registered.")
        
        if errors:
            for error in errors:
                flash(error, "danger")
            return render_template('register.html')
        
        # Create user
        try:
            user = User(
                full_name=full_name,
                username=username,
                email=email,
                phone=phone,
                role=role,
                address=address,
                is_active=True,
                is_verified=False  # In production, send verification email
            )
            user.set_password(password)
            
            db.session.add(user)
            db.session.commit()
            
            # Log action
            log_action('user_registered', 'User', user.id)
            
            # Create welcome notification
            create_notification(
                title="Welcome to MWD System!",
                text=f"Your account has been created successfully. Welcome, {user.full_name or user.username}!",
                level='success',
                user_id=user.id,
                category='account'
            )
            
            flash(f"Account created successfully! Welcome, {user.full_name or user.username}. Please log in.", "success")
            return redirect(url_for('login'))
            
        except Exception as e:
            db.session.rollback()
            flash(f"An error occurred during registration: {str(e)}", "danger")
            return render_template('register.html')
    
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    """User login"""
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        remember = request.form.get('remember', False)
        
        if not username or not password:
            flash("Please provide both username and password.", "warning")
            return render_template('login.html')
        
        user = User.query.filter_by(username=username).first()
        
        if not user or not user.check_password(password):
            flash("Invalid username or password.", "danger")
            log_action('login_failed', 'User', None)
            return render_template('login.html')
        
        if not user.is_active:
            flash("Your account has been deactivated. Please contact support.", "warning")
            return render_template('login.html')
        
        # Login successful
        login_user(user, remember=remember)
        user.update_last_login()
        log_action('login_success', 'User', user.id)
        
        flash(f"Welcome back, {user.full_name or user.username}!", "success")
        
        # Redirect to appropriate dashboard
        next_page = request.args.get('next')
        if next_page:
            return redirect(next_page)
        
        if user.role == 'Buyer':
            return redirect(url_for('buyer_dashboard'))
        elif user.role == 'Seller':
            return redirect(url_for('seller_dashboard'))
        elif user.role == 'Admin':
            return redirect(url_for('admin_dashboard'))
        elif user.role == 'Staff':
            return redirect(url_for('staff_dashboard'))
        
        return redirect(url_for('index'))
    
    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    """User logout"""
    log_action('logout', 'User', current_user.id)
    logout_user()
    flash("Logged out successfully.", "info")
    return redirect(url_for('index'))


# ==================== USER PROFILE ====================

@app.route('/profile')
@login_required
def profile():
    """User profile page"""
    return render_template('profile.html')


@app.route('/profile/edit', methods=['GET', 'POST'])
@login_required
def profile_edit():
    """Edit user profile"""
    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        email = request.form.get('email', '').strip()
        phone = request.form.get('phone', '').strip()
        address = request.form.get('address', '').strip()
        
        errors = []
        
        if email and not validate_email(email):
            errors.append("Invalid email format.")
        
        if phone and not validate_phone(phone):
            errors.append("Invalid phone format.")
        
        # Check if email is taken by another user
        if email and email != current_user.email:
            existing = User.query.filter_by(email=email).first()
            if existing:
                errors.append("Email already registered to another account.")
        
        if errors:
            for error in errors:
                flash(error, "danger")
            return render_template('profile_edit.html')
        
        try:
            old_data = {
                'full_name': current_user.full_name,
                'email': current_user.email,
                'phone': current_user.phone
            }
            
            current_user.full_name = full_name
            current_user.email = email
            current_user.phone = phone
            current_user.address = address
            
            db.session.commit()
            
            log_action('profile_updated', 'User', current_user.id, old_data, {
                'full_name': full_name,
                'email': email,
                'phone': phone
            })
            
            flash("Profile updated successfully!", "success")
            return redirect(url_for('profile'))
            
        except Exception as e:
            db.session.rollback()
            flash(f"An error occurred: {str(e)}", "danger")
    
    return render_template('profile_edit.html')


@app.route('/profile/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    """Change user password"""
    if request.method == 'POST':
        current_password = request.form.get('current_password', '')
        new_password = request.form.get('new_password', '')
        confirm_password = request.form.get('confirm_password', '')
        
        if not current_user.check_password(current_password):
            flash("Current password is incorrect.", "danger")
            return render_template('change_password.html')
        
        if len(new_password) < 6:
            flash("New password must be at least 6 characters long.", "danger")
            return render_template('change_password.html')
        
        if new_password != confirm_password:
            flash("New passwords do not match.", "danger")
            return render_template('change_password.html')
        
        try:
            current_user.set_password(new_password)
            db.session.commit()
            
            log_action('password_changed', 'User', current_user.id)
            
            flash("Password changed successfully!", "success")
            return redirect(url_for('profile'))
            
        except Exception as e:
            db.session.rollback()
            flash(f"An error occurred: {str(e)}", "danger")
    
    return render_template('change_password.html')


# ==================== PRODUCTS ====================

@app.route('/products')
@login_required
def products():
    """Products listing page with search and filters"""
    # Get query parameters
    search_query = request.args.get('q', '').strip()
    category = request.args.get('category', '')
    min_price = request.args.get('min_price', type=float)
    max_price = request.args.get('max_price', type=float)
    sort_by = request.args.get('sort', 'name')
    
    # Base query
    query = Product.query.filter_by(is_active=True)
    
    # Apply filters
    if search_query:
        query = query.filter(
            db.or_(
                Product.name.ilike(f'%{search_query}%'),
                Product.description.ilike(f'%{search_query}%'),
                Product.sku.ilike(f'%{search_query}%')
            )
        )
    
    if category:
        query = query.filter_by(category=category)
    
    if min_price is not None:
        query = query.filter(Product.price >= min_price)
    
    if max_price is not None:
        query = query.filter(Product.price <= max_price)
    
    # Sorting
    if sort_by == 'price_asc':
        query = query.order_by(Product.price.asc())
    elif sort_by == 'price_desc':
        query = query.order_by(Product.price.desc())
    elif sort_by == 'newest':
        query = query.order_by(Product.created_at.desc())
    else:
        query = query.order_by(Product.name.asc())
    
    products = query.all()
    
    # Get categories for filter
    categories = db.session.query(Product.category).filter(
        Product.category.isnot(None),
        Product.is_active == True
    ).distinct().all()
    categories = [c[0] for c in categories if c[0]]
    
    return render_template('products.html', 
                         products=products, 
                         categories=categories,
                         search_query=search_query,
                         selected_category=category,
                         sort_by=sort_by)


@app.route('/product/<int:pid>')
@login_required
def product_detail(pid):
    """Product detail page"""
    product = Product.query.get_or_404(pid)
    
    if not product.is_active:
        flash("This product is no longer available.", "warning")
        return redirect(url_for('products'))
    
    # Get inventory information
    inventories = Inventory.query.filter_by(product_id=pid).all()
    
    # Get demand forecast
    forecast = simple_demand_forecast(pid, days=7)
    
    # Get related products (same category)
    related_products = Product.query.filter(
        Product.category == product.category,
        Product.id != product.id,
        Product.is_active == True
    ).limit(4).all()
    
    return render_template('product_detail.html', 
                         product=product, 
                         inventories=inventories,
                         forecast=forecast,
                         related_products=related_products)


# ==================== SHOPPING CART ====================

@app.route('/cart')
@login_required
@role_required('Buyer')
def cart_view():
    """View shopping cart"""
    cart = get_cart()
    items = []
    total = 0
    
    for pid_str, qty in cart.items():
        product = Product.query.get(int(pid_str))
        if not product or not product.is_active:
            continue
        
        subtotal = product.price * qty
        items.append({
            'product': product,
            'quantity': qty,
            'subtotal': subtotal
        })
        total += subtotal
    
    # Get available warehouses
    warehouses = Warehouse.query.filter_by(is_active=True).all()
    
    # Calculate tax and shipping
    tax = total * 0.1  # 10% tax
    shipping = 5.00 if total < 50 else 0  # Free shipping over $50
    final_total = total + tax + shipping
    
    return render_template('buyer/cart.html', 
                         items=items, 
                         total=total,
                         tax=tax,
                         shipping=shipping,
                         final_total=final_total,
                         warehouses=warehouses)


@app.route('/cart/add/<int:pid>', methods=['POST'])
@login_required
@role_required('Buyer')
def cart_add(pid):
    """Add item to cart"""
    product = Product.query.get_or_404(pid)
    
    if not product.is_active:
        flash("This product is no longer available.", "warning")
        return redirect(url_for('products'))
    
    quantity = int(request.form.get('quantity', 1))
    
    if quantity < 1:
        flash("Invalid quantity.", "danger")
        return redirect(request.referrer or url_for('products'))
    
    # Check stock availability
    total_stock = product.total_stock
    if total_stock < quantity:
        flash(f"Only {total_stock} units available in stock.", "warning")
        return redirect(request.referrer or url_for('products'))
    
    cart = get_cart()
    cart[str(pid)] = cart.get(str(pid), 0) + quantity
    save_cart(cart)
    
    flash(f"Added {quantity} × {product.name} to cart.", "success")
    return redirect(request.referrer or url_for('products'))


@app.route('/cart/update/<int:pid>', methods=['POST'])
@login_required
@role_required('Buyer')
def cart_update(pid):
    """Update cart item quantity"""
    quantity = int(request.form.get('quantity', 1))
    
    if quantity < 1:
        return redirect(url_for('cart_remove', pid=pid))
    
    product = Product.query.get_or_404(pid)
    
    # Check stock
    if product.total_stock < quantity:
        flash(f"Only {product.total_stock} units available.", "warning")
        return redirect(url_for('cart_view'))
    
    cart = get_cart()
    cart[str(pid)] = quantity
    save_cart(cart)
    
    flash("Cart updated.", "success")
    return redirect(url_for('cart_view'))


@app.route('/cart/remove/<int:pid>')
@login_required
@role_required('Buyer')
def cart_remove(pid):
    """Remove item from cart"""
    cart = get_cart()
    cart.pop(str(pid), None)
    save_cart(cart)
    
    flash("Item removed from cart.", "info")
    return redirect(url_for('cart_view'))


@app.route('/cart/clear')
@login_required
@role_required('Buyer')
def cart_clear():
    """Clear all items from cart"""
    clear_cart()
    flash("Cart cleared.", "info")
    return redirect(url_for('cart_view'))


@app.route('/checkout', methods=['POST'])
@login_required
@role_required('Buyer')
def checkout():
    """Process checkout"""
    cart = get_cart()
    
    if not cart:
        flash("Your cart is empty.", "warning")
        return redirect(url_for('cart_view'))
    
    warehouse_id = request.form.get('warehouse_id', type=int)
    shipping_address = request.form.get('shipping_address', '').strip()
    payment_method = request.form.get('payment_method', 'COD')
    notes = request.form.get('notes', '').strip()
    
    if not warehouse_id:
        flash("Please select a warehouse.", "warning")
        return redirect(url_for('cart_view'))
    
    warehouse = Warehouse.query.get(warehouse_id)
    if not warehouse or not warehouse.is_active:
        flash("Invalid warehouse selected.", "danger")
        return redirect(url_for('cart_view'))
    
    try:
        # Create order
        order = Order(
            buyer_id=current_user.id,
            warehouse_id=warehouse_id,
            shipping_address=shipping_address or current_user.address,
            payment_method=payment_method,
            notes=notes,
            status='Pending',
            payment_status='Pending'
        )
        order.generate_order_number()
        
        db.session.add(order)
        db.session.flush()  # Get order ID
        
        # Add order items
        total = 0
        for pid_str, qty in cart.items():
            product = Product.query.get(int(pid_str))
            if not product or not product.is_active:
                continue
            
            # Check stock
            if product.total_stock < qty:
                raise Exception(f"Insufficient stock for {product.name}")
            
            order_item = OrderItem(
                order_id=order.id,
                product_id=product.id,
                quantity=qty,
                price=product.price
            )
            db.session.add(order_item)
            total += product.price * qty
            
            # Reserve inventory
            inventory = Inventory.query.filter_by(
                warehouse_id=warehouse_id,
                product_id=product.id
            ).first()
            
            if inventory and inventory.available_quantity >= qty:
                inventory.reserved_quantity += qty
            else:
                raise Exception(f"Insufficient inventory for {product.name}")
        
        # Calculate totals
        order.total_amount = total
        order.tax_amount = total * 0.1
        order.shipping_cost = 5.00 if total < 50 else 0
        order.calculate_totals()
        
        db.session.commit()
        
        # Clear cart
        clear_cart()
        
        # Create notification
        create_notification(
            title=f"New Order {order.order_number}",
            text=f"Order placed successfully! Total: ${order.final_amount:.2f}",
            level='success',
            user_id=current_user.id,
            category='order',
            link=url_for('order_track', oid=order.id)
        )
        
        # Log action
        log_action('order_created', 'Order', order.id)
        
        flash(f"Order {order.order_number} placed successfully! Total: ${order.final_amount:.2f}", "success")
        return redirect(url_for('order_track', oid=order.id))
        
    except Exception as e:
        db.session.rollback()
        flash(f"Checkout failed: {str(e)}", "danger")
        return redirect(url_for('cart_view'))


# ==================== BUYER DASHBOARD ====================

@app.route('/buyer/dashboard')
@login_required
@role_required('Buyer')
def buyer_dashboard():
    """Buyer dashboard"""
    # Get user orders
    orders = Order.query.filter_by(buyer_id=current_user.id).order_by(Order.created_at.desc()).limit(10).all()
    
    # Calculate statistics
    total_orders = Order.query.filter_by(buyer_id=current_user.id).count()
    total_spent = db.session.query(db.func.sum(Order.final_amount)).filter_by(
        buyer_id=current_user.id,
        payment_status='Paid'
    ).scalar() or 0
    
    pending_orders = Order.query.filter_by(
        buyer_id=current_user.id,
        status='Pending'
    ).count()
    
    # Cart info
    cart = get_cart()
    cart_count = sum(cart.values())
    
    # Recent notifications
    notifications = Notification.query.filter_by(
        user_id=current_user.id
    ).order_by(Notification.created_at.desc()).limit(5).all()
    
    return render_template('buyer/dashboard.html',
                         orders=orders,
                         total_orders=total_orders,
                         total_spent=total_spent,
                         pending_orders=pending_orders,
                         cart_count=cart_count,
                         notifications=notifications)


@app.route('/order/<int:oid>')
@login_required
def order_track(oid):
    """Track order"""
    order = Order.query.get_or_404(oid)
    
    # Check permissions
    if current_user.role == 'Buyer' and order.buyer_id != current_user.id:
        flash("Access denied.", "danger")
        return redirect(url_for('index'))
    
    return render_template('buyer/track_order.html', order=order)


@app.route('/order/<int:oid>/cancel', methods=['POST'])
@login_required
@role_required('Buyer')
def order_cancel(oid):
    """Cancel order"""
    order = Order.query.get_or_404(oid)
    
    if order.buyer_id != current_user.id:
        flash("Access denied.", "danger")
        return redirect(url_for('buyer_dashboard'))
    
    if order.status not in ['Pending', 'Processing']:
        flash("This order cannot be cancelled.", "warning")
        return redirect(url_for('order_track', oid=oid))
    
    try:
        reason = request.form.get('reason', '').strip()
        
        # Release reserved inventory
        for item in order.items.all():
            inventory = Inventory.query.filter_by(
                warehouse_id=order.warehouse_id,
                product_id=item.product_id
            ).first()
            
            if inventory:
                inventory.reserved_quantity = max(0, inventory.reserved_quantity - item.quantity)
        
        order.status = 'Cancelled'
        order.cancelled_reason = reason
        db.session.commit()
        
        # Create notification
        create_notification(
            title=f"Order {order.order_number} Cancelled",
            text=f"Your order has been cancelled. Reason: {reason}",
            level='warning',
            user_id=current_user.id,
            category='order',
            link=url_for('order_track', oid=order.id)
        )
        
        log_action('order_cancelled', 'Order', order.id)
        
        flash("Order cancelled successfully.", "info")
        return redirect(url_for('buyer_dashboard'))
        
    except Exception as e:
        db.session.rollback()
        flash(f"Error cancelling order: {str(e)}", "danger")
        return redirect(url_for('order_track', oid=oid))


# ==================== SELLER DASHBOARD ====================

@app.route('/seller/dashboard')
@login_required
@role_required('Seller')
def seller_dashboard():
    """Seller dashboard"""
    # Get seller's products
    products = Product.query.filter_by(seller_id=current_user.id).order_by(Product.created_at.desc()).all()
    
    # Calculate statistics
    total_products = len(products)
    active_products = sum(1 for p in products if p.is_active)
    
    # Calculate sales
    total_sales = 0
    total_orders = 0
    
    for product in products:
        items = OrderItem.query.join(Order).filter(
            OrderItem.product_id == product.id,
            Order.status != 'Cancelled'
        ).all()
        
        total_sales += sum(item.subtotal for item in items)
        total_orders += len(items)
    
    # Low stock products
    low_stock_products = []
    for product in products:
        if product.is_active and product.total_stock <= product.reorder_level:
            low_stock_products.append(product)
    
    return render_template('seller/dashboard.html',
                         products=products,
                         total_products=total_products,
                         active_products=active_products,
                         total_sales=total_sales,
                         total_orders=total_orders,
                         low_stock_products=low_stock_products)


@app.route('/seller/product/add', methods=['GET', 'POST'])
@login_required
@role_required('Seller')
def seller_add_product():
    if request.method == 'POST':
        try:
            # Get form data
            name = request.form.get('name', '').strip()
            description = request.form.get('description', '').strip()
            price = float(request.form.get('price', 0))
            cost_price = float(request.form.get('cost_price', 0))
            category = request.form.get('category', '').strip()
            brand = request.form.get('brand', '').strip()
            weight = float(request.form.get('weight', 0)) if request.form.get('weight') else None
            reorder_level = int(request.form.get('reorder_level', 50))

            # Validation
            if not name:
                flash("Product name is required.", "danger")
                return render_template('seller/add_product.html')

            if price <= 0:
                flash("Price must be greater than zero.", "danger")
                return render_template('seller/add_product.html')

            # Create product
            product = Product(
                name=name,
                description=description,
                price=price,
                cost_price=cost_price,
                category=category,
                brand=brand,
                weight=weight,
                reorder_level=reorder_level,
                sku=generate_sku(),
                seller_id=current_user.id,
                is_active=True
            )

            db.session.add(product)
            db.session.commit()

            # ✅ Create zero-stock inventory entries for all active warehouses
            warehouses = Warehouse.query.filter_by(is_active=True).all()
            for wh in warehouses:
                inv = Inventory(
                    warehouse_id=wh.id,
                    product_id=product.id,
                    quantity=0,
                    reserved_quantity=0,
                    min_stock_level=reorder_level,
                    max_stock_level=1000
                )
                db.session.add(inv)

            db.session.commit()

            # Log action
            log_action('product_created', 'Product', product.id)

            # Notification
            create_notification(
                title="New Product Added",
                text=f"Product '{product.name}' has been added to your catalog.",
                level='success',
                user_id=current_user.id,
                category='product'
            )

            flash(f"✅ Product '{product.name}' added successfully!", "success")
            return redirect(url_for('seller_dashboard'))

        except ValueError:
            flash("Invalid number format. Please check your input.", "danger")
        except Exception as e:
            db.session.rollback()
            flash(f"Error adding product: {str(e)}", "danger")

    # Dropdown category list
    categories = db.session.query(Product.category).filter(Product.category.isnot(None)).distinct().all()
    categories = sorted([c[0] for c in categories if c[0]])

    return render_template('seller/add_product.html', categories=categories)

@app.route('/seller/product/<int:pid>/edit', methods=['GET', 'POST'])
@login_required
@role_required('Seller')
def seller_edit_product(pid):
    """Edit product"""
    product = Product.query.get_or_404(pid)
    
    if product.seller_id != current_user.id:
        flash("Access denied.", "danger")
        return redirect(url_for('seller_dashboard'))
    
    if request.method == 'POST':
        try:
            old_data = {
                'name': product.name,
                'price': product.price,
                'description': product.description
            }
            
            # Update product
            product.name = request.form.get('name', '').strip()
            product.description = request.form.get('description', '').strip()
            product.price = float(request.form.get('price', 0))
            product.cost_price = float(request.form.get('cost_price', 0))
            product.category = request.form.get('category', '').strip()
            product.brand = request.form.get('brand', '').strip()
            product.weight = float(request.form.get('weight', 0)) if request.form.get('weight') else None
            product.reorder_level = int(request.form.get('reorder_level', 50))
            
            if not product.name:
                flash("Product name is required.", "danger")
                return render_template('seller/edit_product.html', product=product)
            
            if product.price <= 0:
                flash("Price must be greater than zero.", "danger")
                return render_template('seller/edit_product.html', product=product)
            
            db.session.commit()
            
            # Log action
            log_action('product_updated', 'Product', product.id, old_data, {
                'name': product.name,
                'price': product.price,
                'description': product.description
            })
            
            flash("Product updated successfully!", "success")
            return redirect(url_for('seller_dashboard'))
            
        except ValueError:
            flash("Invalid number format. Please check your input.", "danger")
        except Exception as e:
            db.session.rollback()
            flash(f"Error updating product: {str(e)}", "danger")
    
    # Get categories
    categories = db.session.query(Product.category).filter(
        Product.category.isnot(None)
    ).distinct().all()
    categories = sorted([c[0] for c in categories if c[0]])
    
    return render_template('seller/edit_product.html', product=product, categories=categories)


@app.route('/seller/product/<int:pid>/toggle', methods=['POST'])
@login_required
@role_required('Seller')
def seller_toggle_product(pid):
    """Toggle product active status"""
    product = Product.query.get_or_404(pid)
    
    if product.seller_id != current_user.id:
        flash("Access denied.", "danger")
        return redirect(url_for('seller_dashboard'))
    
    try:
        product.is_active = not product.is_active
        db.session.commit()
        
        status = "activated" if product.is_active else "deactivated"
        log_action(f'product_{status}', 'Product', product.id)
        
        flash(f"Product {status} successfully!", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Error: {str(e)}", "danger")
    
    return redirect(url_for('seller_dashboard'))


@app.route('/seller/product/<int:pid>/delete', methods=['POST'])
@login_required
@role_required('Seller')
def seller_delete_product(pid):
    """Delete product"""
    product = Product.query.get_or_404(pid)
    
    if product.seller_id != current_user.id:
        flash("Access denied.", "danger")
        return redirect(url_for('seller_dashboard'))
    
    # Check if product has orders
    if product.order_items.count() > 0:
        flash("Cannot delete product with existing orders. Deactivate instead.", "warning")
        return redirect(url_for('seller_dashboard'))
    
    try:
        product_name = product.name
        db.session.delete(product)
        db.session.commit()
        
        log_action('product_deleted', 'Product', pid)
        
        flash(f"Product '{product_name}' deleted successfully.", "info")
    except Exception as e:
        db.session.rollback()
        flash(f"Error deleting product: {str(e)}", "danger")
    
    return redirect(url_for('seller_dashboard'))

@app.route('/seller/orders')
@login_required
@role_required('Seller')
def seller_orders():
    orders = []
    for order in Order.query.order_by(Order.created_at.desc()).all():
        seller_total = 0
        for item in order.items:
            if item.product.seller_id == current_user.id:
                seller_total += item.subtotal
        if seller_total > 0:
            orders.append((order, seller_total))

    return render_template('seller/orders.html', orders=orders)


@app.route('/seller/inventory')
@login_required
@role_required('Seller')
def seller_inventory():
    products = Product.query.filter_by(seller_id=current_user.id, is_active=True).all()
    inventory_data = []

    for product in products:
        inv_list = Inventory.query.filter_by(product_id=product.id).all()
        inventory_data.append((product, inv_list))

    return render_template('seller/inventory.html', inventory_data=inventory_data)

@app.route('/seller/order/<int:oid>')
@login_required
@role_required('Seller')
def seller_order_detail(oid):
    order = Order.query.get_or_404(oid)
    items = [i for i in order.items if i.product.seller_id == current_user.id]
    seller_total = sum(i.subtotal for i in items)

    if not items:
        flash("You do not have products in this order.", "warning")
        return redirect(url_for('seller_orders'))

    return render_template(
        'seller/order_detail.html',
        order=order,
        items=items,
        seller_total=seller_total
    )


# ==================== STAFF DASHBOARD ====================

@app.route('/staff/dashboard')
@login_required
@role_required('Staff')
def staff_dashboard():
    # Orders staff needs to process
    orders = Order.query.filter(Order.status.in_(["Pending", "Processing"])).order_by(Order.created_at.desc()).all()

    pending_orders = Order.query.filter_by(status='Pending').count()
    processing_orders = Order.query.filter_by(status='Processing').count()

    # Low stock alerts (any inventory with quantity <= min_stock_level)
    low_stock = Inventory.query.filter(Inventory.quantity <= Inventory.min_stock_level).limit(10).all()
    low_stock_count = len(low_stock)

    return render_template('staff/dashboard.html',
        orders=orders,
        pending_orders=pending_orders,
        processing_orders=processing_orders,
        low_stock=low_stock,
        low_stock_count=low_stock_count
    )

@app.route('/staff/transfer', methods=['GET', 'POST'])
@login_required
@role_required('Staff')
def staff_transfer():
    products = Product.query.filter_by(is_active=True).all()
    warehouses = Warehouse.query.filter_by(is_active=True).all()

    # Display stock for selected product
    stock_map = {}
    product_id = request.args.get('product_id', type=int)

    if product_id:
        for w in warehouses:
            inv = Inventory.query.filter_by(warehouse_id=w.id, product_id=product_id).first()
            stock_map[w.id] = inv.available_quantity if inv else 0
    else:
        for w in warehouses:
            stock_map[w.id] = "-"

    # Handle Transfer Action
    if request.method == "POST":
        product_id = int(request.form['product_id'])
        source_id = int(request.form['source_id'])
        dest_id = int(request.form['dest_id'])
        qty = int(request.form['qty'])

        if source_id == dest_id:
            flash("Source and destination warehouse cannot be the same.", "danger")
            return redirect(url_for('staff_transfer'))

        source = Inventory.query.filter_by(product_id=product_id, warehouse_id=source_id).first()
        dest = Inventory.query.filter_by(product_id=product_id, warehouse_id=dest_id).first()

        # ✅ Ensure stock exists
        if not source or source.quantity < qty:
            flash("Not enough stock available in source warehouse.", "danger")
            return redirect(url_for('staff_transfer'))

        # ✅ Remove stock from source
        source.quantity -= qty

        # ✅ Add to destination (create inventory entry if missing)
        if dest:
            dest.quantity += qty
        else:
            dest = Inventory(
                product_id=product_id,
                warehouse_id=dest_id,
                quantity=qty,
                reserved_quantity=0,
                min_stock_level=10,
                max_stock_level=500
            )
            db.session.add(dest)

        db.session.commit()

        flash("✅ Stock transferred successfully!", "success")
        log_action('stock_transfer', 'Inventory', product_id)
        return redirect(url_for('staff_dashboard'))

    return render_template('staff/transfer.html',
                           products=products,
                           warehouses=warehouses,
                           stock_map=stock_map)

@app.route('/staff/order/<int:oid>', methods=['GET', 'POST'])
@login_required
@role_required('Staff')
def staff_order_process(oid):
    order = Order.query.get_or_404(oid)

    # Show inventory per item
    display_items = []
    for item in order.items:
        inv = Inventory.query.filter_by(product_id=item.product_id, warehouse_id=order.warehouse_id).first()
        display_items.append((item, inv))

    if request.method == "POST":
        action = request.form.get("action")

        if action == "processing":
            order.status = "Processing"

        elif action == "shipped":
            tracking = request.form.get("tracking_number")
            if tracking:
                order.tracking_number = tracking

            # Deduct stock permanently (reserved stock release)
            for item in order.items:
                inv = Inventory.query.filter_by(product_id=item.product_id, warehouse_id=order.warehouse_id).first()
                if inv:
                    inv.quantity -= item.quantity
                    inv.reserved_quantity = max(inv.reserved_quantity - item.quantity, 0)

            order.status = "Shipped"

        elif action == "delivered":
            order.status = "Delivered"
            order.delivered_at = datetime.utcnow()

        db.session.commit()
        flash("Order status updated successfully!", "success")
        log_action("order_status_updated", "Order", order.id)
        return redirect(url_for('staff_dashboard'))

    return render_template('staff/order_process.html',
                           order=order,
                           display_items=display_items)

# ==================== ADMIN DASHBOARD ====================

@app.route('/admin/dashboard')
@login_required
@role_required('Admin')
def admin_dashboard():
    """Admin dashboard"""
    # Statistics
    total_orders = Order.query.count()
    total_users = User.query.count()
    total_products = Product.query.filter_by(is_active=True).count()
    active_warehouses = Warehouse.query.filter_by(is_active=True).count()
    total_stock = db.session.query(db.func.sum(Inventory.quantity)).scalar() or 0
    
    # Recent orders
    recent_orders = Order.query.order_by(Order.created_at.desc()).limit(10).all()
    
    # Low inventory alert
    low_inventories = Inventory.query.filter(Inventory.quantity <= 50).limit(10).all()
    
    # Demand forecasts
    products = Product.query.filter_by(is_active=True).limit(8).all()
    forecasts = {p.id: simple_demand_forecast(p.id, days=7) for p in products}
    
    # Revenue statistics
    today = datetime.utcnow().date()
    this_month = datetime.utcnow().replace(day=1)
    
    today_revenue = db.session.query(db.func.sum(Order.final_amount)).filter(
        db.func.date(Order.created_at) == today,
        Order.payment_status == 'Paid'
    ).scalar() or 0
    
    month_revenue = db.session.query(db.func.sum(Order.final_amount)).filter(
        Order.created_at >= this_month,
        Order.payment_status == 'Paid'
    ).scalar() or 0
    
    return render_template('admin/dashboard.html',
                         total_orders=total_orders,
                         total_users=total_users,
                         total_products=total_products,
                         active_warehouses=active_warehouses,
                         total_stock=total_stock,
                         recent_orders=recent_orders,
                         low_inventories=low_inventories,
                         products=products,
                         forecasts=forecasts,
                         today_revenue=today_revenue,
                         month_revenue=month_revenue)


# ==================== ADMIN - USER MANAGEMENT ====================

@app.route('/admin/users')
@login_required
@role_required('Admin')
def admin_users():
    """User management"""
    search = request.args.get('q', '').strip()
    role_filter = request.args.get('role', '')
    
    query = User.query
    
    if search:
        query = query.filter(
            db.or_(
                User.username.ilike(f'%{search}%'),
                User.email.ilike(f'%{search}%'),
                User.full_name.ilike(f'%{search}%')
            )
        )
    
    if role_filter:
        query = query.filter_by(role=role_filter)
    
    users = query.order_by(User.created_at.desc()).all()
    roles = ['Admin', 'Buyer', 'Seller', 'Staff']
    
    return render_template('admin/users.html', users=users, roles=roles, search=search, role_filter=role_filter)


@app.route('/admin/user/<int:uid>/toggle', methods=['POST'])
@login_required
@role_required('Admin')
def admin_toggle_user(uid):
    """Toggle user active status"""
    user = User.query.get_or_404(uid)
    
    if user.id == current_user.id:
        flash("You cannot deactivate your own account.", "warning")
        return redirect(url_for('admin_users'))
    
    try:
        user.is_active = not user.is_active
        db.session.commit()
        
        status = "activated" if user.is_active else "deactivated"
        log_action(f'user_{status}', 'User', user.id)
        
        flash(f"User {user.username} {status} successfully!", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Error: {str(e)}", "danger")
    
    return redirect(url_for('admin_users'))

@app.route('/admin/user/<int:uid>/role', methods=['POST'])
@login_required
@role_required('Admin')
def admin_change_user_role(uid):
    """Change user role"""
    user = User.query.get_or_404(uid)
    new_role = request.form.get('role')

    valid_roles = ['Admin', 'Buyer', 'Seller', 'Staff']

    if new_role not in valid_roles:
        flash("Invalid role selected.", "danger")
        return redirect(url_for('admin_users'))

    old_role = user.role
    user.role = new_role
    
    try:
        db.session.commit()
        log_action('user_role_changed', 'User', uid, old_role, new_role)
        flash(f"Role updated: {user.username} → {new_role}", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Error updating role: {str(e)}", "danger")

    return redirect(url_for('admin_users'))


@app.route('/admin/user/<int:uid>/delete', methods=['POST'])
@login_required
@role_required('Admin')
def admin_delete_user(uid):
    """Delete user account"""
    user = User.query.get_or_404(uid)

    if user.id == current_user.id:
        flash("You cannot delete your own account.", "warning")
        return redirect(url_for('admin_users'))

    # Check if user has orders or products before deleting
    if user.orders.count() > 0 or user.products.count() > 0:
        flash("Cannot delete user with linked products or orders. Disable instead.", "warning")
        return redirect(url_for('admin_users'))

    try:
        db.session.delete(user)
        db.session.commit()
        log_action('user_deleted', 'User', uid)
        flash("User deleted successfully.", "info")
    except Exception as e:
        db.session.rollback()
        flash(f"Error deleting user: {str(e)}", "danger")

    return redirect(url_for('admin_users'))


@app.route('/admin/warehouses')
@login_required
@role_required('Admin')
def admin_warehouses():
    warehouses = Warehouse.query.order_by(Warehouse.created_at.desc()).all()
    return render_template('admin/warehouses.html', warehouses=warehouses)


@app.route('/admin/warehouse/add', methods=['GET', 'POST'])
@login_required
@role_required('Admin')
def admin_add_warehouse():
    if request.method == 'POST':
        try:
            name = request.form.get('name').strip()
            capacity = int(request.form.get('capacity', 1000))
            location = request.form.get('location')
            address = request.form.get('address')
            manager_name = request.form.get('manager_name')
            contact_phone = request.form.get('contact_phone')
            contact_email = request.form.get('contact_email')

            if not name:
                flash("Warehouse name is required.", "danger")
                return render_template('admin/add_warehouse.html')

            warehouse = Warehouse(
                name=name,
                code=generate_warehouse_code(),
                capacity=capacity,
                location=location,
                address=address,
                manager_name=manager_name,
                contact_phone=contact_phone,
                contact_email=contact_email
            )

            db.session.add(warehouse)
            db.session.commit()
            log_action('warehouse_created', 'Warehouse', warehouse.id)

            flash("Warehouse added successfully!", "success")
            return redirect(url_for('admin_warehouses'))

        except Exception as e:
            db.session.rollback()
            flash(f"Error: {str(e)}", "danger")

    return render_template('admin/add_warehouse.html')


@app.route('/admin/warehouse/<int:wid>/edit', methods=['GET', 'POST'])
@login_required
@role_required('Admin')
def admin_edit_warehouse(wid):
    warehouse = Warehouse.query.get_or_404(wid)

    if request.method == 'POST':
        old_data = warehouse.__dict__.copy()
        try:
            warehouse.name = request.form.get('name')
            warehouse.capacity = int(request.form.get('capacity', warehouse.capacity))
            warehouse.location = request.form.get('location')
            warehouse.address = request.form.get('address')
            warehouse.manager_name = request.form.get('manager_name')
            warehouse.contact_phone = request.form.get('contact_phone')
            warehouse.contact_email = request.form.get('contact_email')

            db.session.commit()
            log_action('warehouse_updated', 'Warehouse', wid, old_data, warehouse.__dict__)
            flash("Warehouse updated successfully!", "success")
            return redirect(url_for('admin_warehouses'))

        except Exception as e:
            db.session.rollback()
            flash(f"Error: {str(e)}", "danger")

    return render_template('admin/edit_warehouse.html', warehouse=warehouse)


@app.route('/admin/warehouse/<int:wid>/toggle', methods=['POST'])
@login_required
@role_required('Admin')
def admin_toggle_warehouse(wid):
    warehouse = Warehouse.query.get_or_404(wid)

    try:
        warehouse.is_active = not warehouse.is_active
        db.session.commit()
        status = "activated" if warehouse.is_active else "deactivated"
        log_action(f'warehouse_{status}', 'Warehouse', wid)
        flash(f"Warehouse {status} successfully!", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Error: {str(e)}", "danger")

    return redirect(url_for('admin_warehouses'))


if __name__ == '__main__':
    # Create tables if they don't exist
    with app.app_context():
        db.create_all()
        create_initial_admin()  # Create default admin user
        create_sample_data()    # Create sample data for testing
    
    # Run the application
    app.run(debug=True, host='0.0.0.0', port=5000)
