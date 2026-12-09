// mobile_inventory_scanner/lib/models.dart

class DesktopDevice {
  const DesktopDevice({
    required this.name,
    required this.id,
    required this.baseUrl,
  });

  final String name;
  final String id;
  final String baseUrl;
}

class ScanEntry {
  const ScanEntry({
    required this.barcode,
    required this.message,
    required this.time,
  });

  final String barcode;
  final String message;
  final DateTime time;
}

class AuthUser {
  const AuthUser({
    required this.userId,
    required this.username,
    required this.fullName,
    required this.role,
  });

  factory AuthUser.fromJson(Map<String, dynamic> json) {
    return AuthUser(
      userId: (json['user_id'] as num?)?.toInt() ?? 0,
      username: json['username'] as String? ?? '',
      fullName: json['full_name'] as String? ?? json['username'] as String? ?? 'Utilisateur',
      role: json['role'] as String? ?? 'Technician',
    );
  }

  Map<String, dynamic> toJson() => {
        'user_id': userId,
        'username': username,
        'full_name': fullName,
        'role': role,
      };

  final int userId;
  final String username;
  final String fullName;
  final String role;
}

class SavedAccount {
  const SavedAccount({
    required this.id,
    required this.serverUrl,
    required this.serverName,
    required this.username,
    required this.password,
    required this.userId,
    required this.fullName,
    required this.role,
    required this.savedAt,
  });

  factory SavedAccount.fromJson(Map<String, dynamic> json) {
    return SavedAccount(
      id: json['id'] as String? ?? '',
      serverUrl: json['server_url'] as String? ?? '',
      serverName: json['server_name'] as String? ?? 'StockLam PC',
      username: json['username'] as String? ?? '',
      password: json['password'] as String? ?? '',
      userId: (json['user_id'] as num?)?.toInt() ?? 0,
      fullName: json['full_name'] as String? ?? '',
      role: json['role'] as String? ?? 'Technician',
      savedAt: DateTime.tryParse(json['saved_at'] as String? ?? '') ?? DateTime.now(),
    );
  }

  Map<String, dynamic> toJson() => {
        'id': id,
        'server_url': serverUrl,
        'server_name': serverName,
        'username': username,
        'password': password,
        'user_id': userId,
        'full_name': fullName,
        'role': role,
        'saved_at': savedAt.toIso8601String(),
      };

  final String id;
  final String serverUrl;
  final String serverName;
  final String username;
  final String password;
  final int userId;
  final String fullName;
  final String role;
  final DateTime savedAt;
}

class OrderSessionItem {
  const OrderSessionItem({
    required this.productId,
    required this.name,
    required this.ref,
    required this.quantity,
    required this.unitPriceTtc,
    required this.lineTotal,
  });

  factory OrderSessionItem.fromJson(Map<String, dynamic> json) {
    return OrderSessionItem(
      productId: (json['product_id'] as num?)?.toInt() ?? 0,
      name: json['name'] as String? ?? '',
      ref: json['ref'] as String? ?? '---',
      quantity: (json['quantity'] as num?)?.toInt() ?? 1,
      unitPriceTtc: (json['unit_price_ttc'] as num?)?.toDouble() ?? 0.0,
      lineTotal: (json['line_total'] as num?)?.toDouble() ?? 0.0,
    );
  }

  final int productId;
  final String name;
  final String ref;
  final int quantity;
  final double unitPriceTtc;
  final double lineTotal;
}

class OrderSession {
  const OrderSession({
    required this.sessionId,
    required this.label,
    this.clientId,
    this.clientName = '',
    this.clientPhone = '',
    this.deliveryAddress = '',
    required this.itemCount,
    required this.totalTtc,
    required this.isActive,
    required this.createdBy,
    required this.items,
  });

  factory OrderSession.fromJson(Map<String, dynamic> json) {
    final rawItems = json['items'] as List<dynamic>? ?? [];
    return OrderSession(
      sessionId: json['session_id'] as String? ?? '',
      label: json['label'] as String? ?? '',
      clientId: (json['client_id'] as num?)?.toInt(),
      clientName: json['client_name'] as String? ?? '',
      clientPhone: json['client_phone'] as String? ?? '',
      deliveryAddress: json['delivery_address'] as String? ?? '',
      itemCount: (json['item_count'] as num?)?.toInt() ?? 0,
      totalTtc: (json['total_ttc'] as num?)?.toDouble() ?? 0.0,
      isActive: json['is_active'] as bool? ?? false,
      createdBy: json['created_by'] as String? ?? '',
      items: rawItems
          .map((e) => OrderSessionItem.fromJson(e as Map<String, dynamic>))
          .toList(),
    );
  }

  final String sessionId;
  final String label;
  final int? clientId;
  final String clientName;
  final String clientPhone;
  final String deliveryAddress;
  final int itemCount;
  final double totalTtc;
  final bool isActive;
  final String createdBy;
  final List<OrderSessionItem> items;
}

class OrderClient {
  const OrderClient({
    required this.clientId,
    required this.fullName,
    required this.phone,
    this.address = '',
    this.city = '',
    required this.priceTier,
  });

  factory OrderClient.fromJson(Map<String, dynamic> json) {
    return OrderClient(
      clientId: (json['client_id'] as num?)?.toInt() ?? 1,
      fullName: json['full_name'] as String? ?? 'Client Divers',
      phone: json['phone'] as String? ?? '',
      address: json['address'] as String? ?? '',
      city: json['city'] as String? ?? '',
      priceTier: json['price_tier'] as String? ?? 'Prix_1',
    );
  }

  final int clientId;
  final String fullName;
  final String phone;
  final String address;
  final String city;
  final String priceTier;
}

class OrderCatalogProduct {
  const OrderCatalogProduct({
    required this.productId,
    required this.productName,
    required this.brandMark,
    required this.ref,
    required this.colorFinish,
    required this.availableQty,
    required this.price1,
    required this.price2,
    required this.price3,
    required this.barcode,
  });

  factory OrderCatalogProduct.fromJson(Map<String, dynamic> json) {
    return OrderCatalogProduct(
      productId: (json['product_id'] as num?)?.toInt() ?? 0,
      productName: json['product_name'] as String? ?? '',
      brandMark: json['brand_mark'] as String? ?? '',
      ref: json['ref'] as String? ?? '---',
      colorFinish: json['color_finish'] as String? ?? 'Standard',
      availableQty: (json['available_qty'] as num?)?.toInt() ?? 0,
      price1: (json['price_1'] as num?)?.toDouble() ?? 0.0,
      price2: (json['price_2'] as num?)?.toDouble() ?? 0.0,
      price3: (json['price_3'] as num?)?.toDouble() ?? 0.0,
      barcode: json['barcode'] as String? ?? '',
    );
  }

  final int productId;
  final String productName;
  final String brandMark;
  final String ref;
  final String colorFinish;
  final int availableQty;
  final double price1;
  final double price2;
  final double price3;
  final String barcode;
}

