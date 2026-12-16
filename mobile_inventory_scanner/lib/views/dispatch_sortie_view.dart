// mobile_inventory_scanner/lib/views/dispatch_sortie_view.dart

import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../api_client.dart';
import '../models.dart';
import 'scanner_camera_widget.dart';

class DispatchSortieView extends StatefulWidget {
  const DispatchSortieView({
    super.key,
    required this.api,
    required this.connected,
    this.currentUser,
  });

  final ApiClient api;
  final bool connected;
  final AuthUser? currentUser;

  @override
  State<DispatchSortieView> createState() => _DispatchSortieViewState();
}

class _DispatchSortieViewState extends State<DispatchSortieView> {
  final TextEditingController _queueSearchController = TextEditingController();
  final TextEditingController _scanController = TextEditingController();
  final FocusNode _scanFocus = FocusNode();
  final GlobalKey<ScannerCameraWidgetState> _cameraKey =
      GlobalKey<ScannerCameraWidgetState>();

  Timer? _resumeTimer;
  List<DispatchBon> _orders = const [];
  List<DispatchTransporter> _transporters = const [];
  String _statusFilter = 'pending'; // pending | completed | all
  bool _loading = false;
  bool _submitting = false;
  bool _queueCameraOpen = false;
  bool _scanCameraOpen = false;
  String? _feedback;
  bool _feedbackIsError = false;

  DispatchBon? _selectedBon;
  int? _selectedTransporterId;
  final Map<int, List<String>> _scannedByProduct = {};
  final Set<String> _usedSerials = {};

  int get _userId => widget.currentUser?.userId ?? 1;

  @override
  void initState() {
    super.initState();
    if (widget.connected) {
      unawaited(_refreshQueue());
    }
  }

  @override
  void didUpdateWidget(covariant DispatchSortieView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.connected && !oldWidget.connected) {
      unawaited(_refreshQueue());
    }
  }

  @override
  void dispose() {
    _resumeTimer?.cancel();
    _queueSearchController.dispose();
    _scanController.dispose();
    _scanFocus.dispose();
    super.dispose();
  }

  void _setFeedback(String? msg, {bool isError = false}) {
    if (!mounted) return;
    setState(() {
      _feedback = msg;
      _feedbackIsError = isError;
    });
  }

  Future<void> _refreshQueue({int? keepOrderId}) async {
    if (!widget.connected) return;
    setState(() => _loading = true);
    try {
      final res = await widget.api.fetchDispatchQueue();
      if (!mounted) return;
      DispatchBon? refreshedSelected;
      if (keepOrderId != null) {
        for (final o in res.orders) {
          if (o.orderId == keepOrderId) {
            refreshedSelected = o;
            break;
          }
        }
      }
      setState(() {
        _orders = res.orders;
        _transporters = res.transporters;
        if (refreshedSelected != null) {
          _selectedBon = refreshedSelected;
          _selectedTransporterId = refreshedSelected.transporterId;
        }
      });
    } catch (e) {
      _setFeedback('Erreur chargement Sortie Magasin: $e', isError: true);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  List<DispatchBon> get _filteredOrders {
    final q = _queueSearchController.text.trim().toLowerCase();
    return _orders.where((o) {
      if (_statusFilter == 'pending' && o.isCompleted) return false;
      if (_statusFilter == 'completed' && !o.isCompleted) return false;
      if (q.isEmpty) return true;
      return o.orderNumber.toLowerCase().contains(q) ||
          o.exitBondNumber.toLowerCase().contains(q) ||
          o.clientName.toLowerCase().contains(q) ||
          o.clientPhone.toLowerCase().contains(q) ||
          o.deliveryLocation.toLowerCase().contains(q) ||
          o.transporterName.toLowerCase().contains(q);
    }).toList();
  }

  void _openBon(DispatchBon bon) {
    setState(() {
      _selectedBon = bon;
      _selectedTransporterId = bon.transporterId;
      _scannedByProduct.clear();
      _usedSerials.clear();
      _queueCameraOpen = false;
      _scanCameraOpen = false;
      _feedback = null;
    });
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && !bon.isCompleted) {
        _scanFocus.requestFocus();
      }
    });
  }

  void _closeBon() {
    _resumeTimer?.cancel();
    setState(() {
      _selectedBon = null;
      _scanCameraOpen = false;
      _feedback = null;
    });
  }

  Future<void> _onQueueBarcodeScanned(String raw) async {
    final code = raw.trim();
    if (code.isEmpty) return;
    setState(() {
      _queueSearchController.text = code;
      _queueCameraOpen = false;
    });
    final matches = _orders.where((o) {
      final low = code.toLowerCase();
      return o.orderNumber.toLowerCase() == low ||
          o.exitBondNumber.toLowerCase() == low ||
          o.orderId.toString() == low;
    }).toList();
    if (matches.length == 1) {
      _openBon(matches.first);
    }
  }

  Future<void> _assignTransporter(int? transporterId) async {
    final bon = _selectedBon;
    if (bon == null) return;
    DispatchTransporter? chosen;
    for (final t in _transporters) {
      if (t.transporterId == transporterId) {
        chosen = t;
        break;
      }
    }
    setState(() => _selectedTransporterId = transporterId);
    try {
      await widget.api.assignDispatchTransporter(
        orderId: bon.orderId,
        transporterId: transporterId,
        transporterName: chosen?.fullName,
        transporterPhone: chosen?.phone,
        userId: _userId,
        exitBondId: bon.exitBondId,
        allowClear: true,
      );
      unawaited(HapticFeedback.selectionClick());
      _setFeedback(
        chosen != null
            ? 'Transporteur assigné : ${chosen.fullName}'
            : 'Transporteur retiré du bon.',
      );
      await _refreshQueue(keepOrderId: bon.orderId);
    } catch (e) {
      _setFeedback('Erreur assignation transporteur : $e', isError: true);
    }
  }

  Future<void> _processProductScan(String rawScan) async {
    final bon = _selectedBon;
    if (bon == null || bon.isCompleted) return;
    final clean = rawScan.trim();
    if (clean.isEmpty) return;

    _scanController.clear();
    final codePart = clean.contains('::') ? clean.split('::').last.trim() : clean;

    if (_usedSerials.contains(codePart)) {
      unawaited(HapticFeedback.heavyImpact());
      _setFeedback('Numéro de série déjà scanné : $codePart', isError: true);
      _scheduleCameraResume();
      return;
    }

    // 1. Try instant local match against line barcode/ref first
    int? matchedProductId;
    bool isSerial = clean.contains('::');
    for (final ln in bon.lines) {
      final bcTokens = ln.barcode
          .split(',')
          .map((e) => e.trim().toLowerCase())
          .where((e) => e.isNotEmpty)
          .toSet();
      final low = codePart.toLowerCase();
      if (bcTokens.contains(low) ||
          (ln.primaryRef.isNotEmpty && ln.primaryRef.toLowerCase() == low) ||
          (clean.contains('::') &&
              clean.split('::').first.trim() == ln.productId.toString())) {
        final already = _scannedByProduct[ln.productId]?.length ?? 0;
        if (already < ln.quantityOrdered) {
          matchedProductId = ln.productId;
          break;
        }
        matchedProductId ??= ln.productId;
      }
    }

    // 2. If not matched locally, ask backend universal barcode/serial resolver
    if (matchedProductId == null) {
      try {
        final res = await widget.api.resolveDispatchBarcode(clean);
        if (res['success'] == true && res['product_id'] != null) {
          matchedProductId = (res['product_id'] as num).toInt();
          isSerial = res['is_serial'] == true;
        } else {
          unawaited(HapticFeedback.heavyImpact());
          _setFeedback(
            res['message'] as String? ?? 'Code non reconnu : $codePart',
            isError: true,
          );
          _scheduleCameraResume();
          return;
        }
      } catch (e) {
        _setFeedback('Erreur résolution code : $e', isError: true);
        _scheduleCameraResume();
        return;
      }
    }

    // 3. Match line needing scans
    DispatchBonLine? targetLine;
    bool alreadyFull = false;
    for (final ln in bon.lines) {
      if (ln.productId == matchedProductId) {
        final cur = _scannedByProduct[ln.productId]?.length ?? 0;
        if (cur < ln.quantityOrdered) {
          targetLine = ln;
          break;
        }
        alreadyFull = true;
      }
    }

    if (targetLine == null) {
      unawaited(HapticFeedback.heavyImpact());
      _setFeedback(
        alreadyFull
            ? 'Quantité déjà complète pour ce produit ($codePart).'
            : 'Article inattendu pour ce bon ($codePart).',
        isError: true,
      );
      _scheduleCameraResume();
      return;
    }

    setState(() {
      _scannedByProduct.putIfAbsent(targetLine!.productId, () => []).add(codePart);
      if (isSerial) _usedSerials.add(codePart);
    });
    unawaited(HapticFeedback.lightImpact());
    final nowCnt = _scannedByProduct[targetLine.productId]!.length;
    _setFeedback(
      '✓ ${targetLine.productName} ($nowCnt/${targetLine.quantityOrdered})',
    );
    _scheduleCameraResume();
  }

  void _scheduleCameraResume() {
    if (!_scanCameraOpen) return;
    _resumeTimer?.cancel();
    _resumeTimer = Timer(const Duration(milliseconds: 550), () {
      _cameraKey.currentState?.resume();
    });
  }

  void _manualStep(DispatchBonLine ln, int delta) {
    if (_selectedBon == null || _selectedBon!.isCompleted) return;
    final list = _scannedByProduct.putIfAbsent(ln.productId, () => []);
    if (delta > 0 && list.length < ln.quantityOrdered) {
      setState(() {
        list.add(ln.barcode.isNotEmpty ? ln.barcode : 'PID-${ln.productId}');
      });
      unawaited(HapticFeedback.selectionClick());
    } else if (delta < 0 && list.isNotEmpty) {
      setState(() {
        final removed = list.removeLast();
        _usedSerials.remove(removed);
      });
    }
  }

  Future<void> _submitDispatch({bool forceOverride = false}) async {
    final bon = _selectedBon;
    if (bon == null || bon.isCompleted || _submitting) return;

    int totalReq = 0;
    int totalDone = 0;
    final payloadItems = <Map<String, dynamic>>[];

    for (final ln in bon.lines) {
      totalReq += ln.quantityOrdered;
      final codes = _scannedByProduct[ln.productId] ?? const [];
      totalDone += codes.length;
      if (codes.isNotEmpty) {
        payloadItems.add({
          'product_id': ln.productId,
          'scanned_codes': codes,
          'serial_numbers': codes.where((c) => _usedSerials.contains(c)).toList(),
        });
      }
    }

    if (totalDone < totalReq && !forceOverride) {
      final confirm = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: const Text('Sortie partielle (Bon Rouge)'),
          content: Text(
            'Seulement $totalDone/$totalReq unité(s) scannée(s).\n'
            'Voulez-vous forcer la sortie partielle ?',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: const Text('Annuler'),
            ),
            FilledButton(
              style: FilledButton.styleFrom(backgroundColor: const Color(0xFFB91C1C)),
              onPressed: () => Navigator.of(ctx).pop(true),
              child: const Text('Forcer la Sortie'),
            ),
          ],
        ),
      );
      if (confirm != true) return;
      forceOverride = true;
    }

    DispatchTransporter? chosen;
    for (final t in _transporters) {
      if (t.transporterId == _selectedTransporterId) {
        chosen = t;
        break;
      }
    }

    setState(() => _submitting = true);
    try {
      final res = await widget.api.validateDispatchBon(
        orderId: bon.orderId,
        items: payloadItems,
        userId: _userId,
        forceOverride: forceOverride,
        transporterId: _selectedTransporterId,
        transporterName: chosen?.fullName,
        transporterPhone: chosen?.phone,
      );
      if (!mounted) return;
      unawaited(HapticFeedback.mediumImpact());
      final exitNo = res['exit_bond_number'] ?? '';
      final gatePass = res['gate_pass_code'] ?? '';
      _setFeedback('Sortie validée : $exitNo (Pass: $gatePass)');
      await _refreshQueue(keepOrderId: bon.orderId);
      setState(() => _scanCameraOpen = false);
    } catch (e) {
      _setFeedback('Erreur validation Sortie : $e', isError: true);
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  String _shortBondType(String btype) {
    switch (btype.toUpperCase()) {
      case 'BON_C':
        return 'PC';
      case 'BON_CREDIT':
        return 'CR';
      case 'BON_LIVRAISON':
        return 'PL';
      default:
        return btype;
    }
  }

  @override
  Widget build(BuildContext context) {
    if (!widget.connected) {
      return const Center(
        child: Padding(
          padding: EdgeInsets.all(24),
          child: Text(
            'Connectez-vous au PC StockLam pour accéder à la Sortie Magasin.',
            textAlign: TextAlign.center,
            style: TextStyle(color: Color(0xFF64748B), fontSize: 14),
          ),
        ),
      );
    }

    if (_selectedBon != null) {
      return _buildBonScanView(_selectedBon!);
    }
    return _buildQueueView();
  }

  Widget _buildQueueView() {
    final orders = _filteredOrders;
    final pendingCnt = _orders.where((o) => !o.isCompleted).length;
    final compCnt = _orders.where((o) => o.isCompleted).length;

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 10, 12, 6),
          child: Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _queueSearchController,
                  decoration: InputDecoration(
                    hintText: 'Rechercher / Scanner N° Bon, Client...',
                    isDense: true,
                    prefixIcon: const Icon(Icons.search, size: 20),
                    suffixIcon: _queueSearchController.text.isNotEmpty
                        ? IconButton(
                            icon: const Icon(Icons.clear, size: 18),
                            onPressed: () => setState(() => _queueSearchController.clear()),
                          )
                        : null,
                  ),
                  onChanged: (_) => setState(() {}),
                  onSubmitted: _onQueueBarcodeScanned,
                ),
              ),
              const SizedBox(width: 8),
              IconButton.filledTonal(
                tooltip: 'Scanner N° Bon par caméra',
                onPressed: () => setState(() => _queueCameraOpen = !_queueCameraOpen),
                icon: Icon(_queueCameraOpen ? Icons.close : Icons.qr_code_scanner),
              ),
              IconButton(
                tooltip: 'Actualiser',
                onPressed: _loading ? null : () => _refreshQueue(),
                icon: const Icon(Icons.refresh),
              ),
            ],
          ),
        ),
        if (_queueCameraOpen)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
            child: SizedBox(
              height: 190,
              child: ClipRRect(
                borderRadius: BorderRadius.circular(10),
                child: ScannerCameraWidget(
                  onCodeDetected: _onQueueBarcodeScanned,
                  onClose: () => setState(() => _queueCameraOpen = false),
                ),
              ),
            ),
          ),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
          child: Row(
            children: [
              ChoiceChip(
                label: Text('En attente ($pendingCnt)'),
                selected: _statusFilter == 'pending',
                onSelected: (_) => setState(() => _statusFilter = 'pending'),
              ),
              const SizedBox(width: 8),
              ChoiceChip(
                label: Text('Complétés ($compCnt)'),
                selected: _statusFilter == 'completed',
                onSelected: (_) => setState(() => _statusFilter = 'completed'),
              ),
              const SizedBox(width: 8),
              ChoiceChip(
                label: Text('Tous (${_orders.length})'),
                selected: _statusFilter == 'all',
                onSelected: (_) => setState(() => _statusFilter = 'all'),
              ),
            ],
          ),
        ),
        if (_loading) const LinearProgressIndicator(),
        Expanded(
          child: orders.isEmpty
              ? const Center(
                  child: Text(
                    'Aucun bon trouvé.',
                    style: TextStyle(color: Color(0xFF64748B)),
                  ),
                )
              : RefreshIndicator(
                  onRefresh: () => _refreshQueue(),
                  child: ListView.separated(
                    padding: const EdgeInsets.all(12),
                    itemCount: orders.length,
                    separatorBuilder: (_, __) => const SizedBox(height: 8),
                    itemBuilder: (ctx, i) => _buildBonCard(orders[i]),
                  ),
                ),
        ),
      ],
    );
  }

  Widget _buildBonCard(DispatchBon o) {
    final comp = o.isCompleted;
    return Card(
      child: InkWell(
        borderRadius: BorderRadius.circular(10),
        onTap: () => _openBon(o),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                    decoration: BoxDecoration(
                      color: const Color(0xFFE6F4F1),
                      borderRadius: BorderRadius.circular(6),
                    ),
                    child: Text(
                      '${_shortBondType(o.bondType)} • ${o.orderNumber}',
                      style: const TextStyle(
                        fontWeight: FontWeight.w800,
                        fontSize: 12,
                        color: Color(0xFF007572),
                      ),
                    ),
                  ),
                  const Spacer(),
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                    decoration: BoxDecoration(
                      color: comp ? const Color(0xFFDCFCE7) : const Color(0xFFFEF3C7),
                      borderRadius: BorderRadius.circular(6),
                    ),
                    child: Text(
                      comp
                          ? (o.exitBondNumber.isNotEmpty ? o.exitBondNumber : 'Sorti')
                          : 'En attente',
                      style: TextStyle(
                        fontWeight: FontWeight.w700,
                        fontSize: 11,
                        color: comp ? const Color(0xFF15803D) : const Color(0xFFB45309),
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 6),
              Text(
                o.clientName,
                style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 14),
              ),
              if (o.deliveryDetailsSummary.isNotEmpty || o.clientPhone.isNotEmpty || o.deliveryLocation.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 2),
                  child: Text(
                    [
                      if (o.clientPhone.isNotEmpty) o.clientPhone,
                      if (o.deliveryDetailsSummary.isNotEmpty)
                        o.deliveryDetailsSummary
                      else if (o.deliveryLocation.isNotEmpty)
                        o.deliveryLocation,
                    ].join(' • '),
                    style: TextStyle(
                      fontSize: 12,
                      color: o.isWithDelivery ? const Color(0xFF0E7471) : const Color(0xFF64748B),
                      fontWeight: o.isWithDelivery ? FontWeight.w600 : FontWeight.normal,
                    ),
                  ),
                ),
              const SizedBox(height: 6),
              Row(
                children: [
                  Text(
                    '${o.totalDispatchedQty}/${o.totalOrderedQty} unité(s)',
                    style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
                  ),
                  const SizedBox(width: 10),
                  if (o.transporterName.isNotEmpty)
                    Expanded(
                      child: Text(
                        '🚚 ${o.transporterName}',
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 12,
                          color: Color(0xFF0F766E),
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    )
                  else
                    const Spacer(),
                  Text(
                    '${o.totalTtc.toStringAsFixed(0)} DA',
                    style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildBonScanView(DispatchBon bon) {
    int totalReq = 0;
    int totalDone = 0;
    for (final ln in bon.lines) {
      totalReq += ln.quantityOrdered;
      totalDone += bon.isCompleted
          ? ln.quantityDispatched
          : (_scannedByProduct[ln.productId]?.length ?? 0);
    }

    return Column(
      children: [
        Container(
          padding: const EdgeInsets.fromLTRB(8, 8, 12, 8),
          decoration: const BoxDecoration(
            color: Color(0xFFF8FAFC),
            border: Border(bottom: BorderSide(color: Color(0xFFE2E8F0))),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  IconButton(
                    icon: const Icon(Icons.arrow_back),
                    onPressed: _closeBon,
                  ),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          '${_shortBondType(bon.bondType)} • ${bon.orderNumber}',
                          style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15),
                        ),
                        Text(
                          '${bon.clientName}${bon.clientPhone.isNotEmpty ? ' • ${bon.clientPhone}' : ''}',
                          style: const TextStyle(fontSize: 12, color: Color(0xFF475569)),
                        ),
                        if (bon.deliveryDetailsSummary.isNotEmpty || bon.deliveryLocation.isNotEmpty)
                          Text(
                            bon.deliveryDetailsSummary.isNotEmpty
                                ? bon.deliveryDetailsSummary
                                : bon.deliveryLocation,
                            style: TextStyle(
                              fontSize: 11.5,
                              color: bon.isWithDelivery ? const Color(0xFF0E7471) : const Color(0xFF64748B),
                              fontWeight: bon.isWithDelivery ? FontWeight.w600 : FontWeight.normal,
                            ),
                          ),
                        if (bon.deliveryNotes.isNotEmpty && !bon.deliveryDetailsSummary.contains(bon.deliveryNotes))
                          Text(
                            bon.deliveryNotes,
                            style: const TextStyle(fontSize: 11, color: Color(0xFF64748B)),
                          ),
                      ],
                    ),
                  ),
                  Text(
                    '$totalDone / $totalReq',
                    style: TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w900,
                      color: totalDone >= totalReq && totalReq > 0
                          ? const Color(0xFF15803D)
                          : const Color(0xFF007572),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 8),
              DropdownButtonFormField<int?>(
                value: _transporters.any((t) => t.transporterId == _selectedTransporterId)
                    ? _selectedTransporterId
                    : null,
                isExpanded: true,
                decoration: const InputDecoration(
                  labelText: 'Responsable Transport (1 par Bon)',
                  isDense: true,
                  prefixIcon: Icon(Icons.local_shipping_outlined, size: 18),
                ),
                items: [
                  const DropdownMenuItem<int?>(
                    value: null,
                    child: Text('-- Sans transporteur --'),
                  ),
                  ..._transporters.map(
                    (t) => DropdownMenuItem<int?>(
                      value: t.transporterId,
                      child: Text(
                        t.phone.isNotEmpty ? '${t.fullName} (${t.phone})' : t.fullName,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                  ),
                ],
                onChanged: _assignTransporter,
              ),
            ],
          ),
        ),
        if (!bon.isCompleted)
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
            child: Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _scanController,
                    focusNode: _scanFocus,
                    decoration: const InputDecoration(
                      hintText: 'Scanner code-barres / série...',
                      isDense: true,
                      prefixIcon: Icon(Icons.qr_code, size: 20),
                    ),
                    onSubmitted: _processProductScan,
                  ),
                ),
                const SizedBox(width: 8),
                FilledButton.tonalIcon(
                  onPressed: () => setState(() => _scanCameraOpen = !_scanCameraOpen),
                  icon: Icon(_scanCameraOpen ? Icons.videocam_off : Icons.camera_alt),
                  label: Text(_scanCameraOpen ? 'Fermer' : 'Caméra'),
                ),
              ],
            ),
          ),
        if (_scanCameraOpen && !bon.isCompleted)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
            child: SizedBox(
              height: 195,
              child: ClipRRect(
                borderRadius: BorderRadius.circular(10),
                child: ScannerCameraWidget(
                  key: _cameraKey,
                  onCodeDetected: _processProductScan,
                  onClose: () => setState(() => _scanCameraOpen = false),
                ),
              ),
            ),
          ),
        if (_feedback != null)
          Container(
            width: double.infinity,
            margin: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
            decoration: BoxDecoration(
              color: _feedbackIsError
                  ? const Color(0xFFFEE2E2)
                  : const Color(0xFFDCFCE7),
              borderRadius: BorderRadius.circular(8),
            ),
            child: Text(
              _feedback!,
              style: TextStyle(
                fontSize: 12.5,
                fontWeight: FontWeight.w700,
                color: _feedbackIsError
                    ? const Color(0xFFB91C1C)
                    : const Color(0xFF15803D),
              ),
            ),
          ),
        Expanded(
          child: ListView.separated(
            padding: const EdgeInsets.all(12),
            itemCount: bon.lines.length,
            separatorBuilder: (_, __) => const SizedBox(height: 8),
            itemBuilder: (ctx, i) {
              final ln = bon.lines[i];
              final scanned = bon.isCompleted
                  ? ln.quantityDispatched
                  : (_scannedByProduct[ln.productId]?.length ?? 0);
              final done = scanned >= ln.quantityOrdered;
              return Card(
                color: done ? const Color(0xFFF0FDF4) : Colors.white,
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                  child: Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              ln.productName,
                              style: const TextStyle(
                                fontWeight: FontWeight.bold,
                                fontSize: 13.5,
                              ),
                            ),
                            const SizedBox(height: 2),
                            Text(
                              [
                                if (ln.brandMark.isNotEmpty) ln.brandMark,
                                if (ln.colorFinish.isNotEmpty) ln.colorFinish,
                                if (ln.barcode.isNotEmpty) 'BC: ${ln.barcode}',
                                if (ln.primaryRef.isNotEmpty) 'Réf: ${ln.primaryRef}',
                              ].join(' • '),
                              style: const TextStyle(
                                fontSize: 11.5,
                                color: Color(0xFF64748B),
                              ),
                            ),
                          ],
                        ),
                      ),
                      if (!bon.isCompleted) ...[
                        IconButton(
                          icon: const Icon(Icons.remove_circle_outline, size: 20),
                          onPressed: scanned > 0 ? () => _manualStep(ln, -1) : null,
                        ),
                        IconButton(
                          icon: const Icon(Icons.add_circle_outline, size: 20),
                          onPressed: !done ? () => _manualStep(ln, 1) : null,
                        ),
                      ],
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                        decoration: BoxDecoration(
                          color: done ? const Color(0xFF15803D) : const Color(0xFFE2E8F0),
                          borderRadius: BorderRadius.circular(14),
                        ),
                        child: Text(
                          '$scanned / ${ln.quantityOrdered}',
                          style: TextStyle(
                            fontWeight: FontWeight.w800,
                            fontSize: 12.5,
                            color: done ? Colors.white : const Color(0xFF0F172A),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              );
            },
          ),
        ),
        if (!bon.isCompleted)
          SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 6, 12, 10),
              child: SizedBox(
                width: double.infinity,
                height: 46,
                child: FilledButton.icon(
                  onPressed: _submitting ? null : () => _submitDispatch(),
                  icon: _submitting
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: Colors.white,
                          ),
                        )
                      : const Icon(Icons.local_shipping),
                  label: Text(
                    totalDone >= totalReq && totalReq > 0
                        ? 'Valider la Sortie ($totalDone/$totalReq)'
                        : 'Valider / Sortie ($totalDone/$totalReq)',
                    style: const TextStyle(fontWeight: FontWeight.w800),
                  ),
                ),
              ),
            ),
          )
        else
          SafeArea(
            top: false,
            child: Container(
              width: double.infinity,
              margin: const EdgeInsets.fromLTRB(12, 4, 12, 10),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: const Color(0xFFDCFCE7),
                borderRadius: BorderRadius.circular(10),
              ),
              child: Text(
                'Sortie déjà validée : ${bon.exitBondNumber}'
                '${bon.gatePassCode.isNotEmpty ? ' • Pass: ${bon.gatePassCode}' : ''}',
                textAlign: TextAlign.center,
                style: const TextStyle(
                  fontWeight: FontWeight.w800,
                  color: Color(0xFF15803D),
                ),
              ),
            ),
          ),
      ],
    );
  }
}
