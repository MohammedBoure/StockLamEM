// mobile_inventory_scanner/lib/api_client.dart

import 'dart:convert';
import 'package:http/http.dart' as http;
import 'models.dart';

const stockLamMobileApiKey = 'StockLam-Inventaire-Mobile-2026';

String cleanBaseUrl(String value) {
  var cleaned = value.trim().replaceAll(RegExp(r'/+$'), '');
  if (cleaned.isEmpty) return '';
  if (!cleaned.startsWith('http://') && !cleaned.startsWith('https://')) {
    cleaned = 'http://$cleaned';
  }
  final parsed = Uri.tryParse(cleaned);
  if (parsed != null && parsed.host.isNotEmpty && !parsed.hasPort) {
    return parsed.replace(port: 8787).toString().replaceAll(RegExp(r'/+$'), '');
  }
  return cleaned;
}

class ApiClient {
  ApiClient({required this.baseUrl});

  final String baseUrl;

  Map<String, String> get headers => {
        'Content-Type': 'application/json',
        'X-API-Key': stockLamMobileApiKey,
      };

  Uri uri(String path) => Uri.parse('${cleanBaseUrl(baseUrl)}$path');

  Future<Map<String, dynamic>> health({
    Duration timeout = const Duration(seconds: 8),
  }) async {
    final response = await http
        .get(uri('/api/health'), headers: headers)
        .timeout(timeout);
    return _decode(response);
  }

  Future<AuthUser> login({
    required String username,
    required String password,
  }) async {
    final response = await http
        .post(
          uri('/api/auth/login'),
          headers: headers,
          body: jsonEncode({
            'username': username,
            'password': password,
          }),
        )
        .timeout(const Duration(seconds: 8));
    final data = _decode(response);
    if (data['success'] == true && data['user'] != null) {
      return AuthUser.fromJson(data['user'] as Map<String, dynamic>);
    }
    throw Exception(data['message'] ?? 'Échec de l\'authentification');
  }

  Future<List<Map<String, dynamic>>> getUsersList() async {
    final response = await http
        .get(uri('/api/users/list'), headers: headers)
        .timeout(const Duration(seconds: 8));
    final data = _decode(response);
    final list = data['users'] as List<dynamic>? ?? [];
    return list.cast<Map<String, dynamic>>();
  }

  Future<Map<String, dynamic>> sendRemoteBarcode(
    String barcode, {
    int? userId,
    String? userName,
  }) async {
    final response = await http
        .post(
          uri('/api/remote-scans'),
          headers: headers,
          body: jsonEncode({
            'barcode': barcode,
            if (userId != null) 'user_id': userId,
            if (userName != null) 'user_name': userName,
          }),
        )
        .timeout(const Duration(seconds: 8));
    return _decode(response);
  }

  // ---------------------------------------------------------------------------
  // Sessions Commandes (Bureaux -> Commandes)
  // ---------------------------------------------------------------------------
  Future<List<OrderSession>> fetchOrderSessions({String? createdBy}) async {
    final cleanCreator = (createdBy ?? '').trim();
    final target = cleanCreator.isNotEmpty
        ? uri('/api/order-sessions').replace(
            queryParameters: {'created_by': cleanCreator},
          )
        : uri('/api/order-sessions');
    final response = await http
        .get(target, headers: headers)
        .timeout(const Duration(seconds: 6));
    final data = _decode(response);
    final raw = data['sessions'] as List<dynamic>? ?? [];
    return raw
        .map((e) => OrderSession.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<List<OrderClient>> fetchOrderClients({String search = ''}) async {
    final target = uri('/api/order-sessions/clients').replace(
      queryParameters: {
        if (search.trim().isNotEmpty) 'search': search.trim(),
        'limit': '50',
      },
    );
    final response = await http
        .get(target, headers: headers)
        .timeout(const Duration(seconds: 6));
    final data = _decode(response);
    final raw = data['clients'] as List<dynamic>? ?? [];
    return raw
        .map((e) => OrderClient.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<List<OrderCatalogProduct>> searchOrderCatalog({
    String search = '',
    int limit = 25,
  }) async {
    final target = uri('/api/order-sessions/catalog').replace(
      queryParameters: {
        if (search.trim().isNotEmpty) 'search': search.trim(),
        'limit': '$limit',
      },
    );
    final response = await http
        .get(target, headers: headers)
        .timeout(const Duration(seconds: 6));
    final data = _decode(response);
    final raw = data['products'] as List<dynamic>? ?? [];
    return raw
        .map((e) => OrderCatalogProduct.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<OrderSession> createOrderSession({
    int? clientId,
    String? label,
    String? createdBy,
    String? clientName,
    String? clientPhone,
    String? clientAddress,
    String? deliveryAddress,
  }) async {
    final response = await http
        .post(
          uri('/api/order-sessions'),
          headers: headers,
          body: jsonEncode({
            if (clientId != null) 'client_id': clientId,
            if (label != null && label.trim().isNotEmpty) 'label': label.trim(),
            if (createdBy != null && createdBy.trim().isNotEmpty)
              'created_by': createdBy.trim(),
            if (clientName != null && clientName.trim().isNotEmpty)
              'client_name': clientName.trim(),
            if (clientPhone != null && clientPhone.trim().isNotEmpty)
              'client_phone': clientPhone.trim(),
            if (clientAddress != null && clientAddress.trim().isNotEmpty)
              'client_address': clientAddress.trim(),
            if (deliveryAddress != null && deliveryAddress.trim().isNotEmpty)
              'delivery_address': deliveryAddress.trim(),
          }),
        )
        .timeout(const Duration(seconds: 6));
    final data = _decode(response);
    return OrderSession.fromJson(data['session'] as Map<String, dynamic>);
  }

  Future<OrderSession> addOrderSessionItem(
    String sessionId, {
    int? productId,
    String? barcode,
    int quantity = 1,
    String? addedBy,
  }) async {
    final response = await http
        .post(
          uri('/api/order-sessions/$sessionId/items'),
          headers: headers,
          body: jsonEncode({
            if (productId != null) 'product_id': productId,
            if (barcode != null && barcode.trim().isNotEmpty)
              'barcode': barcode.trim(),
            'quantity': quantity,
            if (addedBy != null && addedBy.trim().isNotEmpty)
              'added_by': addedBy.trim(),
          }),
        )
        .timeout(const Duration(seconds: 6));
    final data = _decode(response);
    return OrderSession.fromJson(data['session'] as Map<String, dynamic>);
  }

  Future<OrderSession> updateOrderSessionItemQty(
    String sessionId, {
    required int productId,
    required int delta,
    String? actor,
  }) async {
    final response = await http
        .post(
          uri('/api/order-sessions/$sessionId/items/qty'),
          headers: headers,
          body: jsonEncode({
            'product_id': productId,
            'delta': delta,
            if (actor != null && actor.trim().isNotEmpty) 'actor': actor.trim(),
          }),
        )
        .timeout(const Duration(seconds: 6));
    final data = _decode(response);
    return OrderSession.fromJson(data['session'] as Map<String, dynamic>);
  }

  Future<OrderSession> updateOrderSessionItemPrice(
    String sessionId, {
    required int productId,
    required double unitPrice,
    String? actor,
  }) async {
    final response = await http
        .post(
          uri('/api/order-sessions/$sessionId/items/price'),
          headers: headers,
          body: jsonEncode({
            'product_id': productId,
            'unit_price': unitPrice,
            if (actor != null && actor.trim().isNotEmpty) 'actor': actor.trim(),
          }),
        )
        .timeout(const Duration(seconds: 6));
    final data = _decode(response);
    return OrderSession.fromJson(data['session'] as Map<String, dynamic>);
  }

  Future<List<OrderSession>> deleteOrderSession(
    String sessionId, {
    String? actor,
  }) async {
    final response = await http
        .post(
          uri('/api/order-sessions/$sessionId/delete'),
          headers: headers,
          body: jsonEncode({
            if (actor != null && actor.trim().isNotEmpty) 'actor': actor.trim(),
          }),
        )
        .timeout(const Duration(seconds: 6));
    final data = _decode(response);
    final raw = data['sessions'] as List<dynamic>? ?? [];
    return raw
        .map((e) => OrderSession.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<OrderClient> createOrderClient({
    required String name,
    String? phone,
    String? address,
    String city = 'Jijel',
  }) async {
    final response = await http
        .post(
          uri('/api/order-sessions/clients'),
          headers: headers,
          body: jsonEncode({
            'full_name': name.trim(),
            if (phone != null && phone.trim().isNotEmpty) 'phone': phone.trim(),
            if (address != null && address.trim().isNotEmpty)
              'address': address.trim(),
            'city': city,
          }),
        )
        .timeout(const Duration(seconds: 6));
    final data = _decode(response);
    return OrderClient.fromJson(data['client'] as Map<String, dynamic>);
  }

  Future<OrderSession> updateOrderSessionClient(
    String sessionId, {
    int? clientId,
    String? clientName,
    String? clientPhone,
    String? clientAddress,
    String? deliveryAddress,
    String? actor,
  }) async {
    final response = await http
        .post(
          uri('/api/order-sessions/$sessionId/client'),
          headers: headers,
          body: jsonEncode({
            if (clientId != null) 'client_id': clientId,
            if (clientName != null) 'client_name': clientName.trim(),
            if (clientPhone != null) 'client_phone': clientPhone.trim(),
            if (clientAddress != null)
              'client_address': clientAddress.trim(),
            if (deliveryAddress != null)
              'delivery_address': deliveryAddress.trim(),
            if (actor != null && actor.trim().isNotEmpty) 'actor': actor.trim(),
          }),
        )
        .timeout(const Duration(seconds: 6));
    final data = _decode(response);
    return OrderSession.fromJson(data['session'] as Map<String, dynamic>);
  }

  Future<OrderSession> updateOrderSessionBondType(
    String sessionId,
    String bondType, {
    String? actor,
  }) async {
    final response = await http
        .post(
          uri('/api/order-sessions/$sessionId/bond-type'),
          headers: headers,
          body: jsonEncode({
            'bond_type': bondType,
            if (actor != null && actor.trim().isNotEmpty) 'actor': actor.trim(),
          }),
        )
        .timeout(const Duration(seconds: 6));
    final data = _decode(response);
    return OrderSession.fromJson(data['session'] as Map<String, dynamic>);
  }

  Future<OrderSession> updateOrderSessionDelivery(
    String sessionId, {
    Map<String, dynamic>? deliveryDetails,
    String? actor,
  }) async {
    final response = await http
        .post(
          uri('/api/order-sessions/$sessionId/delivery'),
          headers: headers,
          body: jsonEncode({
            'delivery_details': deliveryDetails,
            if (actor != null && actor.trim().isNotEmpty) 'actor': actor.trim(),
          }),
        )
        .timeout(const Duration(seconds: 6));
    final data = _decode(response);
    return OrderSession.fromJson(data['session'] as Map<String, dynamic>);
  }

  // ---------------------------------------------------------------------------
  // Sortie Magasin (Bureaux -> Sortie Magasin Mobile)
  // ---------------------------------------------------------------------------
  Future<DispatchQueueData> fetchDispatchQueue({
    String statusFilter = 'all',
    String search = '',
  }) async {
    final target = uri('/api/dispatch/queue').replace(
      queryParameters: {
        'status': statusFilter,
        if (search.trim().isNotEmpty) 'q': search.trim(),
      },
    );
    final response = await http
        .get(target, headers: headers)
        .timeout(const Duration(seconds: 8));
    final data = _decode(response);
    final rawOrders = data['orders'] as List<dynamic>? ?? const [];
    final rawTransporters = data['transporters'] as List<dynamic>? ?? const [];
    return DispatchQueueData(
      orders: rawOrders
          .map((e) => DispatchBon.fromJson(e as Map<String, dynamic>))
          .toList(),
      transporters: rawTransporters
          .map((e) => DispatchTransporter.fromJson(e as Map<String, dynamic>))
          .toList(),
    );
  }

  Future<Map<String, dynamic>> resolveDispatchBarcode(String barcode) async {
    final target = uri('/api/dispatch/resolve-barcode').replace(
      queryParameters: {'barcode': barcode.trim()},
    );
    final response = await http
        .get(target, headers: headers)
        .timeout(const Duration(seconds: 5));
    return _decode(response);
  }

  Future<Map<String, dynamic>> assignDispatchTransporter({
    required int orderId,
    int? transporterId,
    String? transporterName,
    String? transporterPhone,
    int userId = 1,
    int? exitBondId,
    bool allowClear = true,
  }) async {
    final response = await http
        .post(
          uri('/api/dispatch/assign-transporter'),
          headers: headers,
          body: jsonEncode({
            'order_id': orderId,
            'transporter_id': transporterId,
            'transporter_name': transporterName,
            'transporter_phone': transporterPhone,
            'user_id': userId,
            if (exitBondId != null) 'exit_bond_id': exitBondId,
            'allow_clear': allowClear,
          }),
        )
        .timeout(const Duration(seconds: 8));
    return _decode(response);
  }

  Future<Map<String, dynamic>> validateDispatchBon({
    required int orderId,
    required List<Map<String, dynamic>> items,
    int userId = 1,
    bool forceOverride = false,
    int? transporterId,
    String? transporterName,
    String? transporterPhone,
  }) async {
    final response = await http
        .post(
          uri('/api/dispatch/validate'),
          headers: headers,
          body: jsonEncode({
            'order_id': orderId,
            'items': items,
            'user_id': userId,
            'force_override': forceOverride,
            if (transporterId != null) 'transporter_id': transporterId,
            if (transporterName != null) 'transporter_name': transporterName,
            if (transporterPhone != null) 'transporter_phone': transporterPhone,
          }),
        )
        .timeout(const Duration(seconds: 12));
    return _decode(response);
  }

  Map<String, dynamic> _decode(http.Response response) {
    final decoded =
        jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
    if (response.statusCode >= 400) {
      throw Exception(decoded['message'] ?? 'Erreur ${response.statusCode}');
    }
    return decoded;
  }
}
