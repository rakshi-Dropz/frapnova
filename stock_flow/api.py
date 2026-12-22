import frappe
from frappe import _
from frappe.utils import now_datetime, flt


def get_recipient_email(user_id):
    """Resolves a valid email address even if user is 'Administrator' or using a dummy local domain."""
    if not user_id or user_id == "Administrator":
        admin_email = frappe.db.get_value("User", "Administrator", "email")
        if admin_email and "@" in admin_email and not (admin_email.endswith("@frapnora.com") or admin_email.endswith("@frapnora.local")):
            return admin_email
        return "rakshitha@dropz.in"

    if "@" in user_id:
        if user_id.endswith("@frapnora.com") or user_id.endswith("@frapnora.local"):
            return "rakshitha@dropz.in"
        return user_id

    user_email = frappe.db.get_value("User", user_id, "email")
    if user_email and "@" in user_email and not (user_email.endswith("@frapnora.com") or user_email.endswith("@frapnora.local")):
        return user_email

    return "rakshitha@dropz.in"


def ensure_cart_and_wishlist_tables():
    """Ensures dedicated cart and wishlist storage exists with matching Frappe collation."""
    frappe.db.sql("""
        CREATE TABLE IF NOT EXISTS `tabStockFlowCart` (
            `name` varchar(140) PRIMARY KEY,
            `user` varchar(140) NOT NULL,
            `item_code` varchar(140) NOT NULL,
            `item_name` varchar(255) NOT NULL,
            `rate` decimal(18,2) DEFAULT 0.00,
            `quantity` decimal(18,2) DEFAULT 1.00,
            `creation` datetime,
            `modified` datetime,
            INDEX `idx_user` (`user`)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
    """)

    frappe.db.sql("""
        CREATE TABLE IF NOT EXISTS `tabStockFlowWishlist` (
            `name` varchar(140) PRIMARY KEY,
            `user` varchar(140) NOT NULL,
            `item_code` varchar(140) NOT NULL,
            `item_name` varchar(255) NOT NULL,
            `rate` decimal(18,2) DEFAULT 0.00,
            `creation` datetime,
            `modified` datetime,
            INDEX `idx_user` (`user`)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
    """)
    frappe.db.commit()


def ensure_restock_log_table():
    """Ensures dedicated restock audit log storage exists with matching Frappe collation."""
    if frappe.db.table_exists("StockFlowRestockLog"):
        return
    frappe.db.sql("""
        CREATE TABLE IF NOT EXISTS `tabStockFlowRestockLog` (
            `name` varchar(140) PRIMARY KEY,
            `item_code` varchar(140) NOT NULL,
            `item_name` varchar(255) NOT NULL,
            `previous_stock` decimal(18,2) DEFAULT 0.00,
            `added_qty` decimal(18,2) DEFAULT 0.00,
            `new_stock` decimal(18,2) DEFAULT 0.00,
            `restocked_by` varchar(140) NOT NULL,
            `restocked_by_name` varchar(255) NOT NULL,
            `creation` datetime,
            INDEX `idx_item_code` (`item_code`),
            INDEX `idx_creation` (`creation`)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
    """)
    frappe.db.commit()


# ==========================================
# CART API
# ==========================================

@frappe.whitelist()
def get_agent_cart():
    ensure_cart_and_wishlist_tables()
    user = frappe.session.user
    if user == "Guest":
        return []

    items = frappe.db.sql("""
        SELECT c.name, c.item_code, c.item_name, c.rate, c.quantity, i.image, i.current_stock
        FROM `tabStock Item` i
        RIGHT JOIN `tabStockFlowCart` c ON c.item_code = i.name COLLATE utf8mb4_unicode_ci
        WHERE c.user = %s
        ORDER BY c.creation DESC
    """, (user,), as_dict=True)

    return items


@frappe.whitelist()
def add_to_agent_cart(item_code, quantity=1):
    ensure_cart_and_wishlist_tables()
    user = frappe.session.user
    if user == "Guest":
        frappe.throw(_("Please log in to add items to your cart."))

    qty = flt(quantity)
    if qty <= 0:
        frappe.throw(_("Quantity must be greater than zero."))

    item = frappe.db.get_value("Stock Item", item_code, ["name", "item_name", "rate", "current_stock"], as_dict=True)
    if not item:
        frappe.throw(_("Item {0} does not exist in the catalog.").format(item_code))

    canonical_code = item.name
    available_stock = flt(item.current_stock or 0)
    if available_stock <= 0:
        frappe.throw(_("{0} is currently out of stock.").format(item.item_name))

    existing = frappe.db.sql("""
        SELECT name, quantity FROM `tabStockFlowCart`
        WHERE user = %s AND item_code = %s
    """, (user, canonical_code), as_dict=True)

    now = now_datetime()

    if existing:
        new_qty = flt(existing[0].quantity) + qty
        if new_qty > available_stock:
            frappe.throw(_("Cannot add {0} more units. Maximum available stock is {1}.").format(qty, available_stock))

        frappe.db.sql("""
            UPDATE `tabStockFlowCart`
            SET quantity = %s, modified = %s
            WHERE name = %s
        """, (new_qty, now, existing[0].name))
    else:
        if qty > available_stock:
            frappe.throw(_("Requested quantity ({0}) exceeds available stock ({1}).").format(qty, available_stock))

        cart_id = frappe.generate_hash(length=12)
        frappe.db.sql("""
            INSERT INTO `tabStockFlowCart` (name, user, item_code, item_name, rate, quantity, creation, modified)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, (cart_id, user, canonical_code, item.item_name, flt(item.rate), qty, now, now))

    frappe.db.commit()
    return {"message": "Success", "item_code": canonical_code}


@frappe.whitelist()
def update_agent_cart_quantity(name, quantity):
    ensure_cart_and_wishlist_tables()
    user = frappe.session.user
    if user == "Guest":
        frappe.throw(_("Please log in to update your cart."))

    qty = flt(quantity)
    row = frappe.db.sql("""
        SELECT name, item_code FROM `tabStockFlowCart`
        WHERE name = %s AND user = %s
    """, (name, user), as_dict=True)

    if not row:
        frappe.throw(_("Cart line not found."))

    if qty <= 0:
        frappe.db.sql("DELETE FROM `tabStockFlowCart` WHERE name = %s AND user = %s", (name, user))
        frappe.db.commit()
        return {"message": "Removed"}

    available_stock = flt(frappe.db.get_value("Stock Item", row[0].item_code, "current_stock") or 0)
    if qty > available_stock:
        frappe.throw(_("Maximum available stock is {0}.").format(int(available_stock)))

    frappe.db.sql("""
        UPDATE `tabStockFlowCart`
        SET quantity = %s, modified = %s
        WHERE name = %s AND user = %s
    """, (qty, now_datetime(), name, user))
    frappe.db.commit()
    return {"message": "Updated"}


@frappe.whitelist()
def remove_from_agent_cart(name=None, cart_id=None):
    ensure_cart_and_wishlist_tables()
    user = frappe.session.user
    target_id = name or cart_id
    if not target_id:
        return

    frappe.db.sql("""
        DELETE FROM `tabStockFlowCart`
        WHERE name = %s AND user = %s
    """, (target_id, user))

    frappe.db.commit()
    return {"message": "Removed"}


@frappe.whitelist()
def checkout_agent_cart(shipping_address="", dispatch_notes=""):
    ensure_cart_and_wishlist_tables()
    user = frappe.session.user
    if user == "Guest":
        frappe.throw(_("Please log in to place an order."))

    clean_address = (shipping_address or "").strip()
    if not clean_address:
        frappe.throw(_("Please enter a shipping destination address before confirming your order."))

    cart_items = frappe.db.sql("""
        SELECT name, item_code, item_name, rate, quantity
        FROM `tabStockFlowCart`
        WHERE user = %s
    """, (user,), as_dict=True)

    if not cart_items:
        frappe.throw(_("Your cart is empty. Please add items before checking out."))

    created_orders = []

    for line in cart_items:
        item_code = line.item_code
        req_qty = flt(line.quantity)

        stock_val = frappe.db.get_value("Stock Item", item_code, ["name", "current_stock", "item_name"], as_dict=True)
        if not stock_val:
            frappe.throw(_("Item {0} is no longer available.").format(item_code))

        canonical_code = stock_val.name
        live_stock = flt(stock_val.current_stock or 0)

        if live_stock < req_qty:
            frappe.throw(_("Insufficient stock for {0}. Only {1} available.").format(stock_val.item_name, live_stock))

        order = frappe.new_doc("Stock Order")

        for field in ["item", "stock_item", "item_code"]:
            if hasattr(order, field) or field in order.as_dict():
                setattr(order, field, canonical_code)

        order.quantity = req_qty
        order.rate = flt(line.rate)
        order.total_amount = flt(line.rate) * req_qty
        order.docstatus = 0

        if hasattr(order, "tracking_status"):
            order.tracking_status = "Pending"
        if hasattr(order, "shipping_address"):
            order.shipping_address = clean_address
        if hasattr(order, "dispatch_notes"):
            order.dispatch_notes = (dispatch_notes or "").strip()
        if hasattr(order, "agent"):
            order.agent = user

        order.insert(ignore_permissions=True)
        created_orders.append(order.name)

        # Single-point deduction at checkout
        new_stock = max(0, live_stock - req_qty)
        frappe.db.set_value("Stock Item", canonical_code, "current_stock", new_stock)

    frappe.db.sql("DELETE FROM `tabStockFlowCart` WHERE user = %s", (user,))
    frappe.db.commit()

    return {
        "status": "success",
        "orders_created": created_orders
    }


# ==========================================
# WISHLIST API
# ==========================================

@frappe.whitelist()
def get_agent_wishlist():
    ensure_cart_and_wishlist_tables()
    user = frappe.session.user
    if user == "Guest":
        return []

    items = frappe.db.sql("""
        SELECT w.name, w.item_code, w.item_name, w.rate, i.image
        FROM `tabStockFlowWishlist` w
        LEFT JOIN `tabStock Item` i ON w.item_code = i.name COLLATE utf8mb4_unicode_ci
        WHERE w.user = %s
        ORDER BY w.creation DESC
    """, (user,), as_dict=True)

    return items


@frappe.whitelist()
def add_to_agent_wishlist(item_code):
    ensure_cart_and_wishlist_tables()
    user = frappe.session.user
    if user == "Guest":
        frappe.throw(_("Please log in to manage your wishlist."))

    item = frappe.db.get_value("Stock Item", item_code, ["name", "item_name", "rate"], as_dict=True)
    if not item:
        frappe.throw(_("Item not found."))

    exists = frappe.db.sql("""
        SELECT name FROM `tabStockFlowWishlist`
        WHERE user = %s AND item_code = %s
    """, (user, item.name), as_dict=True)

    if not exists:
        wishlist_id = frappe.generate_hash(length=12)
        now = now_datetime()
        frappe.db.sql("""
            INSERT INTO `tabStockFlowWishlist` (name, user, item_code, item_name, rate, creation, modified)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (wishlist_id, user, item.name, item.item_name, flt(item.rate), now, now))
        frappe.db.commit()

    return {"message": "Success"}


@frappe.whitelist()
def remove_from_agent_wishlist(name=None, wishlist_id=None):
    ensure_cart_and_wishlist_tables()
    user = frappe.session.user
    target = name or wishlist_id
    if not target:
        return

    frappe.db.sql("DELETE FROM `tabStockFlowWishlist` WHERE name = %s AND user = %s", (target, user))
    frappe.db.commit()
    return {"message": "Removed"}


# ==========================================
# ORDER TRACKING & APPROVALS API
# ==========================================

@frappe.whitelist()
def get_order_tracking(order_id):
    order = frappe.get_doc("Stock Order", order_id)
    order.check_permission("read")

    current_user = frappe.session.user
    roles = frappe.get_roles(current_user)
    is_manager = current_user == "Administrator" or any(
        r in roles for r in ["System Manager", "Stock Manager", "Manager"]
    )

    # Object-level authorization (IDOR / BOLA mitigation)
    order_agent = getattr(order, "agent", None)
    if not is_manager and order.owner != current_user and order_agent != current_user:
        frappe.throw(
            _("Access Denied: You do not have permission to view this order."),
            frappe.PermissionError,
        )

    courier = getattr(order, "courier_name", None) or getattr(order, "courier_partner", "—")
    item_code = getattr(order, "item", getattr(order, "stock_item", order_id))
    item_title = frappe.db.get_value("Stock Item", item_code, "item_name") or item_code

    return {
        "name": order.name,
        "item": item_code,
        "item_name": item_title,
        "quantity": getattr(order, "quantity", 1),
        "total_amount": getattr(order, "total_amount", 0.0),
        "docstatus": order.docstatus,
        "tracking_status": getattr(order, "tracking_status", "Pending"),
        "courier_name": courier or "—",
        "tracking_number": getattr(order, "tracking_number", ""),
    }


@frappe.whitelist()
def update_order_tracking(order_id, status, courier_name="", tracking_number=""):
    user = frappe.session.user
    user_roles = frappe.get_roles(user)

    if user != "Administrator" and "System Manager" not in user_roles and "Stock Manager" not in user_roles and "Manager" not in user_roles:
        frappe.throw(_("Access Denied: You do not have permission to update shipment milestones."), frappe.PermissionError)

    allowed_statuses = ["Pending", "Approved", "Packed", "Dispatched", "Delivered", "Rejected", "Cancelled"]
    if status not in allowed_statuses:
        frappe.throw(_("Invalid status '{0}'.").format(status))

    updates = {"tracking_status": status}
    meta = frappe.get_meta("Stock Order")
    if courier_name:
        if meta.has_field("courier_name"):
            updates["courier_name"] = courier_name
        if meta.has_field("courier_partner"):
            updates["courier_partner"] = courier_name

    if tracking_number and meta.has_field("tracking_number"):
        updates["tracking_number"] = tracking_number

    frappe.db.set_value("Stock Order", order_id, updates)

    if status == "Delivered":
        order = frappe.get_doc("Stock Order", order_id)
        recipient_user = getattr(order, "agent", None) or order.owner
        recipient_email = get_recipient_email(recipient_user)

        message = f"""
        <p>Dear <b>{recipient_user}</b>,</p>
        <p>Good news! Your FRAPNORA order <b>{order_id}</b> has been successfully <b>Delivered</b>.</p>
        <p><b>Courier:</b> {courier_name or 'Standard Dispatch'}<br>
        <b>Tracking / AWB:</b> {tracking_number or 'N/A'}</p>
        <p>Thank you for choosing FRAPNORA.</p>
        <p>Best regards,<br><b>FRAPNORA Warehouse & Logistics</b></p>
        """

        try:
            frappe.sendmail(
                recipients=[recipient_email],
                sender="FRAPNORA Notifications <rakshitha@dropz.in>",
                subject=f"Delivered: Order {order_id}",
                message=message,
                reference_doctype="Stock Order",
                reference_name=order_id,
                now=True
            )
        except Exception as e:
            frappe.log_error(title="Delivery Email Failed", message=str(e))

    frappe.db.commit()
    return {"status": "success", "order_id": order_id, "new_status": status}


@frappe.whitelist()
def approve_stock_order(order_id):
    user = frappe.session.user
    roles = frappe.get_roles(user)
    if user != "Administrator" and "System Manager" not in roles and "Stock Manager" not in roles and "Manager" not in roles:
        frappe.throw(_("Access Denied: You do not have permission to approve orders."), frappe.PermissionError)

    order = frappe.get_doc("Stock Order", order_id)

    if order.docstatus == 2:
        frappe.throw(
            _("Invalid Action: Cannot approve an order that has been cancelled."),
            frappe.ValidationError,
        )

    if order.docstatus == 0:
        order.submit()

    frappe.db.set_value("Stock Order", order_id, "tracking_status", "Approved")
    frappe.db.commit()
    return {"message": "Order approved"}


@frappe.whitelist()
def reject_stock_order(order_id):
    user = frappe.session.user
    roles = frappe.get_roles(user)
    if user != "Administrator" and "System Manager" not in roles and "Stock Manager" not in roles and "Manager" not in roles:
        frappe.throw(_("Access Denied: You do not have permission to reject orders."), frappe.PermissionError)

    order = frappe.get_doc("Stock Order", order_id)
    if order.docstatus == 2:
        frappe.throw(
            _("Invalid Action: Order has already been cancelled/rejected."),
            frappe.ValidationError,
        )

    if order.docstatus == 1:
        order.cancel()
    else:
        updates = {"docstatus": 2}
        if hasattr(order, "tracking_status"):
            updates["tracking_status"] = "Cancelled"
        frappe.db.set_value("Stock Order", order.name, updates)

        item_code = getattr(order, "item", getattr(order, "stock_item", None))
        if item_code and frappe.db.exists("Stock Item", item_code):
            current_stock = flt(frappe.db.get_value("Stock Item", item_code, "current_stock") or 0)
            frappe.db.set_value("Stock Item", item_code, "current_stock", current_stock + flt(order.quantity or 0))

    frappe.db.commit()
    return {"message": "Order rejected"}


@frappe.whitelist()
def cancel_pending_order(order_id):
    user = frappe.session.user
    if user == "Guest":
        frappe.throw(_("Authentication required."), frappe.PermissionError)

    if not order_id or not frappe.db.exists("Stock Order", order_id):
        frappe.throw(_("Stock Order not found."), frappe.DoesNotExistError)

    order = frappe.get_doc("Stock Order", order_id)
    roles = frappe.get_roles(user)
    is_manager = (
        user == "Administrator"
        or "System Manager" in roles
        or "Stock Manager" in roles
        or "Manager" in roles
    )
    order_agent = getattr(order, "agent", None) or order.owner

    if not is_manager and order.owner != user and order_agent != user:
        frappe.throw(
            _("Access Denied: You can only cancel orders placed by your own account."),
            frappe.PermissionError,
        )

    current_status = getattr(order, "tracking_status", None) or "Pending"
    if order.docstatus != 0 or current_status != "Pending":
        frappe.throw(
            _("Invalid Action: Only pending orders can be cancelled. Please contact a manager for approved orders."),
            frappe.ValidationError,
        )

    updates = {"docstatus": 2}
    if hasattr(order, "tracking_status"):
        updates["tracking_status"] = "Cancelled"
    frappe.db.set_value("Stock Order", order.name, updates)

    item_code = getattr(order, "item", getattr(order, "stock_item", None))
    if item_code and frappe.db.exists("Stock Item", item_code):
        current_stock = flt(frappe.db.get_value("Stock Item", item_code, "current_stock") or 0)
        frappe.db.set_value("Stock Item", item_code, "current_stock", current_stock + flt(order.quantity or 0))

    frappe.db.commit()
    return {"status": "cancelled", "order_id": order.name}


# ==========================================
# REVENUE & PERFORMANCE API (STRICT RBAC)
# ==========================================

@frappe.whitelist()
def get_agent_performance_summary():
    """
    CRITICAL SECURITY CHECK:
    Only Managers and Administrators are permitted to view company-wide sales
    and agent performance metrics.
    """
    user = frappe.session.user
    roles = frappe.get_roles(user)

    if user != "Administrator" and "System Manager" not in roles and "Stock Manager" not in roles and "Manager" not in roles:
        frappe.throw(_("Access Denied: You do not have permission to view revenue metrics."), frappe.PermissionError)

    data = frappe.db.sql("""
        SELECT 
            COALESCE(u.full_name, o.owner) AS agent_name,
            o.owner AS agent_email,
            COUNT(o.name) AS total_orders, 
            SUM(o.total_amount) AS total_revenue
        FROM `tabStock Order` o
        LEFT JOIN `tabUser` u ON o.owner = u.name COLLATE utf8mb4_unicode_ci
        WHERE o.docstatus = 1
        GROUP BY o.owner
        ORDER BY total_revenue DESC
    """, as_dict=True)
    return data


# ==========================================
# PRODUCT CRUD (ROLE & PERMISSION CONTROLLED)
# ==========================================

@frappe.whitelist()
def create_stock_item(item_name, category="", rate=0, current_stock=0, image_url=""):
    if not frappe.has_permission("Stock Item", "create"):
        frappe.throw(
            _("Access Denied: You do not have permission to create Stock Items."),
            frappe.PermissionError,
        )

    doc = frappe.new_doc("Stock Item")
    doc.item_name = item_name
    doc.category = category
    doc.rate = flt(rate)
    doc.current_stock = flt(current_stock)
    if image_url:
        doc.image = image_url
    doc.insert()
    frappe.db.commit()
    return doc.as_dict()


@frappe.whitelist()
def update_stock_item(item_code, rate, current_stock, category="", image_url=None):
    if not frappe.has_permission("Stock Item", "write"):
        frappe.throw(
            _("Access Denied: You do not have permission to modify Stock Items."),
            frappe.PermissionError,
        )

    updates = {
        "rate": flt(rate),
        "current_stock": flt(current_stock)
    }
    if category:
        updates["category"] = category
    if image_url is not None and image_url != "":
        updates["image"] = image_url

    frappe.db.set_value("Stock Item", item_code, updates)
    frappe.db.commit()
    return {"message": "Updated"}


@frappe.whitelist()
def restock_stock_item(item_code, add_qty=0):
    roles = frappe.get_roles(frappe.session.user)
    is_allowed = (
        frappe.session.user == "Administrator"
        or "System Manager" in roles
        or "Stock Manager" in roles
        or "Manager" in roles
        or frappe.has_permission("Stock Item", "write")
    )
    if not is_allowed:
        frappe.throw(
            _("Access Denied: Only Stock Managers or Administrators can restock items."),
            frappe.PermissionError,
        )

    add_qty = flt(add_qty)
    if add_qty <= 0:
        frappe.throw(_("Please enter a quantity greater than 0 to add."))

    if not frappe.db.exists("Stock Item", item_code):
        frappe.throw(_("Stock Item {0} not found.").format(item_code))

    item_info = frappe.db.get_value("Stock Item", item_code, ["item_name", "current_stock"], as_dict=True)
    current = flt(item_info.current_stock or 0)
    item_name = item_info.item_name or item_code
    new_stock = current + add_qty
    ensure_restock_log_table()
    frappe.db.set_value("Stock Item", item_code, "current_stock", new_stock)
    log_id = f"RST-{frappe.generate_hash(length=8).upper()}"
    user_id = frappe.session.user
    user_name = frappe.db.get_value("User", user_id, "full_name") or user_id
    now_dt = frappe.utils.now_datetime()
    frappe.db.sql(
        """
        INSERT INTO `tabStockFlowRestockLog`
            (`name`, `item_code`, `item_name`, `previous_stock`, `added_qty`, `new_stock`, `restocked_by`, `restocked_by_name`, `creation`)
        VALUES
            (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (log_id, item_code, item_name, current, add_qty, new_stock, user_id, user_name, now_dt),
    )
    frappe.db.commit()

    return {
        "item_code": item_code,
        "previous_stock": current,
        "added_qty": add_qty,
        "new_stock": new_stock,
    }


@frappe.whitelist()
def get_filtered_orders(search="", status="ALL", date_from="", date_to="", limit=20, offset=0):
    user = frappe.session.user
    if user == "Guest":
        frappe.throw(_("Please log in to view orders."), frappe.PermissionError)

    roles = frappe.get_roles(user)
    is_privileged = (
        user == "Administrator"
        or "System Manager" in roles
        or "Stock Manager" in roles
        or "Manager" in roles
    )

    filters = {}
    if not is_privileged:
        filters["owner"] = user

    if date_from and date_to:
        filters["creation"] = ["between", [f"{date_from} 00:00:00", f"{date_to} 23:59:59"]]
    elif date_from:
        filters["creation"] = [">=", f"{date_from} 00:00:00"]
    elif date_to:
        filters["creation"] = ["<=", f"{date_to} 23:59:59"]

    orders = frappe.get_all(
        "Stock Order",
        filters=filters,
        fields=["name", "owner", "item", "quantity", "rate", "total_amount", "docstatus", "tracking_status", "creation"],
        order_by="creation desc",
        limit_page_length=0,
    )

    # Map item_code -> item_name for display & search
    item_codes = list({o.item for o in orders if o.item})
    item_name_map = {}
    if item_codes:
        items = frappe.get_all("Stock Item", filters={"name": ["in", item_codes]}, fields=["name", "item_name"])
        item_name_map = {i.name: (i.item_name or i.name) for i in items}

    query = (search or "").strip().lower()
    target_status = (status or "ALL").strip().lower()
    results = []

    for o in orders:
        ts = o.tracking_status or ""
        if ts == "Delivered":
            label = "Delivered"
        elif ts == "Dispatched":
            label = "Dispatched"
        elif ts == "Packed":
            label = "Packed"
        elif o.docstatus == 1:
            label = "Approved"
        elif o.docstatus == 2:
            label = ts if ts in ["Cancelled", "Rejected"] else "Cancelled"
        else:
            label = "Pending"

        if target_status != "all" and label.lower() != target_status:
            continue

        item_display = item_name_map.get(o.item, o.item or "")
        creation_str = str(o.creation)[:10] if o.creation else ""
        date_display = o.creation.strftime("%-d %b %Y") if hasattr(o.creation, "strftime") else creation_str

        if query:
            haystack = f"{o.name} {item_display} {o.item or ''} {date_display} {creation_str}".lower()
            if query not in haystack:
                continue

        results.append({
            "name": o.name,
            "item": o.item,
            "item_name": item_display,
            "quantity": o.quantity,
            "total_amount": flt(o.total_amount),
            "docstatus": o.docstatus,
            "tracking_status": ts,
            "status_label": label,
            "date_iso": creation_str,
            "date_display": date_display,
        })

    total = len(results)
    safe_offset = max(0, int(offset or 0))
    safe_limit = int(limit or 0)
    if safe_limit > 0:
        page = results[safe_offset : safe_offset + safe_limit]
        has_more = (safe_offset + safe_limit) < total
    else:
        page = results[safe_offset:]
        has_more = False

    return {
        "orders": page,
        "total": total,
        "offset": safe_offset,
        "limit": safe_limit,
        "has_more": has_more,
    }


@frappe.whitelist()
def get_restock_audit_log(limit=100):
    roles = frappe.get_roles(frappe.session.user)
    is_allowed = (
        frappe.session.user == "Administrator"
        or "System Manager" in roles
        or "Stock Manager" in roles
        or "Manager" in roles
    )
    if not is_allowed:
        frappe.throw(
            _("Access Denied: Only Stock Managers or Administrators can view the restock log."),
            frappe.PermissionError,
        )

    ensure_restock_log_table()
    safe_limit = max(1, min(int(limit or 100), 500))
    rows = frappe.db.sql(
        """
        SELECT `name`, `item_code`, `item_name`, `previous_stock`, `added_qty`, `new_stock`, `restocked_by`, `restocked_by_name`, `creation`
        FROM `tabStockFlowRestockLog`
        ORDER BY `creation` DESC
        LIMIT %s
        """,
        (safe_limit,),
        as_dict=True,
    )

    result = []
    for r in rows:
        dt = r.creation
        dt_str = dt.strftime("%-d %b %Y, %H:%M") if hasattr(dt, "strftime") else str(dt or "")[:16]
        result.append({
            "name": r.name,
            "item_code": r.item_code,
            "item_name": r.item_name,
            "previous_stock": flt(r.previous_stock),
            "added_qty": flt(r.added_qty),
            "new_stock": flt(r.new_stock),
            "restocked_by": r.restocked_by,
            "restocked_by_name": r.restocked_by_name,
            "timestamp": dt_str,
        })
    return result


@frappe.whitelist()
def delete_stock_item(item_code):
    if not frappe.has_permission("Stock Item", "delete"):
        frappe.throw(
            _("Access Denied: You do not have permission to delete Stock Items."),
            frappe.PermissionError,
        )

    frappe.delete_doc("Stock Item", item_code)
    frappe.db.commit()
    return {"message": "Deleted"}