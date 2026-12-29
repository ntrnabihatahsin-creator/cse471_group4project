-- The whole database (PostgreSQL). For reading: the website makes these tables by itself at the first start.

CREATE TABLE "user" (
	id SERIAL NOT NULL, 
	email VARCHAR(120) NOT NULL, 
	pw VARCHAR(255) NOT NULL, 
	role VARCHAR(10), 
	shop VARCHAR(80), 
	owner_name VARCHAR(80), 
	created TIMESTAMP WITHOUT TIME ZONE, 
	is_demo BOOLEAN, 
	opening_cash NUMERIC(12, 2), 
	vat_rate FLOAT, 
	vat_day INTEGER, 
	target_margin FLOAT, 
	wallet_fee_pct FLOAT, 
	profit_goal NUMERIC(12, 2), 
	courier_fee NUMERIC(12, 2), 
	providers VARCHAR(200), 
	couriers VARCHAR(200), 
	auto_match BOOLEAN, 
	cloud_ocr BOOLEAN, 
	notify_email VARCHAR(120), 
	notify_alerts BOOLEAN, 
	notify_monthly BOOLEAN, 
	google_form_id VARCHAR(120), 
	google_sheet_id VARCHAR(120), 
	api_key VARCHAR(64), 
	paused BOOLEAN, 
	last_seen DATE, 
	PRIMARY KEY (id), 
	UNIQUE (email), 
	UNIQUE (api_key)
);

CREATE TABLE audit (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	action VARCHAR(60), 
	detail VARCHAR(250), 
	at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES "user" (id)
);
CREATE INDEX ix_audit_user_id ON audit (user_id);

CREATE TABLE customer (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	name VARCHAR(80), 
	phone VARCHAR(20), 
	address VARCHAR(200), 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES "user" (id)
);
CREATE INDEX ix_customer_phone ON customer (phone);
CREATE INDEX ix_customer_user_id ON customer (user_id);

CREATE TABLE product (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	sku VARCHAR(40), 
	name VARCHAR(80), 
	variant VARCHAR(40), 
	cost NUMERIC(12, 2), 
	price NUMERIC(12, 2), 
	stock INTEGER, 
	low INTEGER, 
	active BOOLEAN, 
	expires DATE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES "user" (id)
);
CREATE INDEX ix_product_user_id ON product (user_id);

CREATE TABLE resolution (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	key VARCHAR(60), 
	title VARCHAR(200), 
	note VARCHAR(200), 
	closed BOOLEAN, 
	at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES "user" (id)
);
CREATE INDEX ix_resolution_user_id ON resolution (user_id);

CREATE TABLE sent_mail (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	kind VARCHAR(10), 
	period VARCHAR(10), 
	result VARCHAR(200), 
	ok BOOLEAN, 
	at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES "user" (id)
);
CREATE INDEX ix_sent_mail_user_id ON sent_mail (user_id);

CREATE TABLE supplier (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	name VARCHAR(80), 
	phone VARCHAR(20), 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES "user" (id)
);
CREATE INDEX ix_supplier_user_id ON supplier (user_id);

CREATE TABLE expense (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	kind VARCHAR(10), 
	category VARCHAR(40), 
	note VARCHAR(120), 
	amount NUMERIC(12, 2), 
	vat_input NUMERIC(12, 2), 
	product_id INTEGER, 
	due_on DATE, 
	paid_on DATE, 
	repeat_day INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES "user" (id), 
	FOREIGN KEY(product_id) REFERENCES product (id)
);
CREATE INDEX ix_expense_paid_on ON expense (paid_on);
CREATE INDEX ix_expense_product_id ON expense (product_id);
CREATE INDEX ix_expense_user_id ON expense (user_id);

CREATE TABLE "order" (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	customer_id INTEGER, 
	code VARCHAR(20), 
	status VARCHAR(12), 
	source VARCHAR(20), 
	source_ref VARCHAR(120), 
	terms VARCHAR(120), 
	advance NUMERIC(12, 2), 
	promised DATE, 
	reminded_on DATE, 
	reminders INTEGER, 
	address VARCHAR(200), 
	delivery NUMERIC(12, 2), 
	discount NUMERIC(12, 2), 
	vat_rate FLOAT, 
	created TIMESTAMP WITHOUT TIME ZONE, 
	courier VARCHAR(40), 
	tracking VARCHAR(60), 
	cod_amount NUMERIC(12, 2), 
	courier_fee NUMERIC(12, 2), 
	packaging NUMERIC(12, 2), 
	dispatched_on DATE, 
	settled_on DATE, 
	deducted BOOLEAN, 
	return_reason VARCHAR(120), 
	resellable BOOLEAN, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES "user" (id), 
	FOREIGN KEY(customer_id) REFERENCES customer (id)
);
CREATE INDEX ix_order_code ON "order" (code);
CREATE INDEX ix_order_created ON "order" (created);
CREATE INDEX ix_order_customer_id ON "order" (customer_id);
CREATE INDEX ix_order_status ON "order" (status);
CREATE INDEX ix_order_user_id ON "order" (user_id);

CREATE TABLE purchase (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	supplier_id INTEGER, 
	status VARCHAR(10), 
	receipt_no VARCHAR(40), 
	receipt_text TEXT, 
	due_on DATE, 
	created TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES "user" (id), 
	FOREIGN KEY(supplier_id) REFERENCES supplier (id)
);
CREATE INDEX ix_purchase_supplier_id ON purchase (supplier_id);
CREATE INDEX ix_purchase_user_id ON purchase (user_id);

CREATE TABLE stock_move (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	product_id INTEGER, 
	qty INTEGER, 
	reason VARCHAR(80), 
	counted INTEGER, 
	at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES "user" (id), 
	FOREIGN KEY(product_id) REFERENCES product (id)
);
CREATE INDEX ix_stock_move_product_id ON stock_move (product_id);
CREATE INDEX ix_stock_move_user_id ON stock_move (user_id);

CREATE TABLE installment (
	id SERIAL NOT NULL, 
	order_id INTEGER, 
	due_on DATE, 
	amount NUMERIC(12, 2), 
	PRIMARY KEY (id), 
	FOREIGN KEY(order_id) REFERENCES "order" (id)
);
CREATE INDEX ix_installment_order_id ON installment (order_id);

CREATE TABLE order_item (
	id SERIAL NOT NULL, 
	order_id INTEGER, 
	product_id INTEGER, 
	name VARCHAR(130), 
	qty INTEGER, 
	price NUMERIC(12, 2), 
	cost NUMERIC(12, 2), 
	PRIMARY KEY (id), 
	FOREIGN KEY(order_id) REFERENCES "order" (id), 
	FOREIGN KEY(product_id) REFERENCES product (id)
);
CREATE INDEX ix_order_item_order_id ON order_item (order_id);
CREATE INDEX ix_order_item_product_id ON order_item (product_id);

CREATE TABLE payment (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	order_id INTEGER, 
	txn_id VARCHAR(30), 
	txn_key VARCHAR(30), 
	amount NUMERIC(12, 2), 
	provider VARCHAR(20), 
	sender VARCHAR(20), 
	paid_at TIMESTAMP WITHOUT TIME ZONE, 
	source VARCHAR(20), 
	verified BOOLEAN, 
	status VARCHAR(10), 
	direction VARCHAR(4), 
	held BOOLEAN, 
	note VARCHAR(160), 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES "user" (id), 
	FOREIGN KEY(order_id) REFERENCES "order" (id)
);
CREATE INDEX ix_payment_order_id ON payment (order_id);
CREATE INDEX ix_payment_paid_at ON payment (paid_at);
CREATE INDEX ix_payment_txn_key ON payment (txn_key);
CREATE INDEX ix_payment_user_id ON payment (user_id);

CREATE TABLE purchase_item (
	id SERIAL NOT NULL, 
	purchase_id INTEGER, 
	product_id INTEGER, 
	qty INTEGER, 
	cost NUMERIC(12, 2), 
	PRIMARY KEY (id), 
	FOREIGN KEY(purchase_id) REFERENCES purchase (id), 
	FOREIGN KEY(product_id) REFERENCES product (id)
);
CREATE INDEX ix_purchase_item_product_id ON purchase_item (product_id);
CREATE INDEX ix_purchase_item_purchase_id ON purchase_item (purchase_id);

CREATE TABLE supplier_payment (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	purchase_id INTEGER, 
	amount NUMERIC(12, 2), 
	method VARCHAR(20), 
	txn_id VARCHAR(30), 
	note VARCHAR(300), 
	paid_on DATE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES "user" (id), 
	FOREIGN KEY(purchase_id) REFERENCES purchase (id)
);
CREATE INDEX ix_supplier_payment_purchase_id ON supplier_payment (purchase_id);
CREATE INDEX ix_supplier_payment_user_id ON supplier_payment (user_id);

CREATE TABLE proof (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	payment_id INTEGER, 
	source VARCHAR(10), 
	txn_id VARCHAR(30), 
	amount NUMERIC(12, 2), 
	provider VARCHAR(20), 
	sender VARCHAR(20), 
	text TEXT, 
	reused BOOLEAN, 
	at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES "user" (id), 
	FOREIGN KEY(payment_id) REFERENCES payment (id)
);
CREATE INDEX ix_proof_payment_id ON proof (payment_id);
CREATE INDEX ix_proof_user_id ON proof (user_id);
