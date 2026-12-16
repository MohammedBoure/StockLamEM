// mobile_inventory_scanner/lib/views/order_sessions_view.dart

import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../api_client.dart';
import '../app_locale.dart';
import '../jijel_locations.dart';
import '../models.dart';
import 'scanner_camera_widget.dart';

class OrderSessionsView extends StatefulWidget {
  const OrderSessionsView({
    super.key,
    required this.api,
    required this.connected,
    this.currentUser,
  });

  final ApiClient api;
  final bool connected;
  final AuthUser? currentUser;

  @override
  State<OrderSessionsView> createState() => _OrderSessionsViewState();
}

class _OrderSessionsViewState extends State<OrderSessionsView> {
  final TextEditingController _inputController = TextEditingController();
  final FocusNode _inputFocus = FocusNode();

  Timer? _searchDebounce;
  Timer? _syncTimer;
  List<OrderSession> _sessions = const [];
  String? _selectedSessionId;
  String? _deleteTargetSessionId;
  List<OrderCatalogProduct> _searchResults = const [];

  bool _loadingSessions = false;
  bool _searching = false;
  bool _submitting = false;
  bool _cameraOpen = false;
  int _qty = 1;
  String? _feedback;
  bool _feedbackIsError = false;

  OrderSession? get _activeSession {
    if (_selectedSessionId == null) return null;
    for (final s in _sessions) {
      if (s.sessionId == _selectedSessionId) return s;
    }
    return null;
  }

  String get _actorName =>
      widget.currentUser?.fullName ?? widget.currentUser?.username ?? 'Mobile';

  @override
  void initState() {
    super.initState();
    _syncTimer = Timer.periodic(const Duration(seconds: 6), (_) {
      unawaited(_silentPollSessions());
    });
    if (widget.connected) {
      unawaited(_refreshSessions());
    }
  }

  @override
  void didUpdateWidget(covariant OrderSessionsView oldWidget) {
    super.didUpdateWidget(oldWidget);
    final userChanged =
        widget.currentUser?.username != oldWidget.currentUser?.username ||
        widget.currentUser?.fullName != oldWidget.currentUser?.fullName;
    if ((widget.connected && !oldWidget.connected) ||
        (widget.connected && userChanged)) {
      unawaited(_refreshSessions());
    } else if (!widget.connected && oldWidget.connected) {
      setState(() {
        _sessions = const [];
        _selectedSessionId = null;
      });
    }
  }

  @override
  void dispose() {
    _syncTimer?.cancel();
    _searchDebounce?.cancel();
    _inputController.dispose();
    _inputFocus.dispose();
    super.dispose();
  }

  void _setFeedback(String? msg, {bool isError = false}) {
    setState(() {
      _feedback = msg;
      _feedbackIsError = isError;
    });
  }

  Future<void> _silentPollSessions() async {
    if (!mounted || !widget.connected || _submitting || _loadingSessions) return;
    try {
      final list = await widget.api.fetchOrderSessions(createdBy: _actorName);
      if (!mounted || _submitting) return;
      String? nextId = _selectedSessionId;
      if (nextId == null || !list.any((s) => s.sessionId == nextId)) {
        nextId = list.isNotEmpty ? list.first.sessionId : null;
      }
      setState(() {
        _sessions = list;
        _selectedSessionId = nextId;
      });
    } catch (_) {}
  }

  Future<void> _refreshSessions({String? selectSessionId}) async {
    if (!widget.connected) return;
    setState(() => _loadingSessions = true);
    try {
      final list = await widget.api.fetchOrderSessions(createdBy: _actorName);
      if (!mounted) return;
      String? nextId = selectSessionId ?? _selectedSessionId;
      if (nextId == null || !list.any((s) => s.sessionId == nextId)) {
        nextId = list.isNotEmpty ? list.first.sessionId : null;
      }
      setState(() {
        _sessions = list;
        _selectedSessionId = nextId;
      });
    } catch (e) {
      if (!mounted) return;
      _setFeedback(e.toString().replaceFirst('Exception: ', ''), isError: true);
    } finally {
      if (mounted) setState(() => _loadingSessions = false);
    }
  }

  /// Création de session avec informations client et lieu de livraison séparés (optionnels).
  Future<void> _createSession({
    int? clientId,
    String? clientName,
    String? clientPhone,
    String? clientAddress,
    String? deliveryAddress,
  }) async {
    if (!widget.connected) {
      _setFeedback('Connectez d’abord le téléphone au serveur PC.', isError: true);
      return;
    }
    setState(() => _submitting = true);
    try {
      final session = await widget.api.createOrderSession(
        clientId: clientId,
        createdBy: _actorName,
        clientName: clientName,
        clientPhone: clientPhone,
        clientAddress: clientAddress,
        deliveryAddress: deliveryAddress,
      );
      if (!mounted) return;
      HapticFeedback.mediumImpact();
      await _refreshSessions(selectSessionId: session.sessionId);
      if (!mounted) return;
      _setFeedback('${session.label} prête — scannez ou ajoutez des produits.');
    } catch (e) {
      if (!mounted) return;
      _setFeedback(e.toString().replaceFirst('Exception: ', ''), isError: true);
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  Future<void> _deleteSession(OrderSession target) async {
    if (!widget.connected || _submitting) return;
    setState(() {
      _submitting = true;
      _deleteTargetSessionId = null;
    });
    try {
      final updatedList = await widget.api.deleteOrderSession(
        target.sessionId,
        actor: _actorName,
      );
      if (!mounted) return;
      HapticFeedback.mediumImpact();
      String? nextId = _selectedSessionId;
      if (nextId == target.sessionId ||
          !updatedList.any((s) => s.sessionId == nextId)) {
        nextId = updatedList.isNotEmpty ? updatedList.first.sessionId : null;
      }
      setState(() {
        _sessions = updatedList;
        _selectedSessionId = nextId;
      });
      _setFeedback('Session « ${target.label} » supprimée.');
    } catch (e) {
      if (!mounted) return;
      _setFeedback(e.toString().replaceFirst('Exception: ', ''), isError: true);
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  /// Feuille légère partagée pour créer une session ou assigner/ajouter un client
  /// avec séparation entre la localisation du client et le lieu de livraison de la commande.
  Future<void> _promptSessionClientSheet({OrderSession? existingSession}) async {
    if (!widget.connected) {
      _setFeedback('Connectez d’abord le téléphone au serveur PC.', isError: true);
      return;
    }
    final isEdit = existingSession != null;
    final existingName = existingSession?.clientName.trim() ?? '';
    final nameCtrl = TextEditingController(
      text: existingName.isNotEmpty ? existingName : 'زبون جديد',
    );
    final phoneCtrl = TextEditingController(
      text: existingSession?.clientPhone ?? '',
    );
    final clientAddrCtrl = TextEditingController(
      text: existingSession?.clientAddress ?? '',
    );
    final deliveryAddrCtrl = TextEditingController(
      text: existingSession?.deliveryAddress ?? '',
    );
    final clientSearchCtrl = TextEditingController();

    int? pickedClientId = existingSession?.clientId;
    bool saveAsNewClient = false;
    List<OrderClient> clientMatches = const [];
    bool loadingClients = false;
    Timer? clientDebounce;

    final confirmed = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.white,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(16)),
      ),
      builder: (ctx) {
        return StatefulBuilder(
          builder: (ctx, setSheetState) {
            void runClientSearch(String query) {
              clientDebounce?.cancel();
              final q = query.trim();
              if (q.isEmpty) {
                setSheetState(() => clientMatches = const []);
                return;
              }
              clientDebounce = Timer(const Duration(milliseconds: 220), () async {
                setSheetState(() => loadingClients = true);
                try {
                  final list = await widget.api.fetchOrderClients(search: q);
                  if (!ctx.mounted) return;
                  setSheetState(() => clientMatches = list.take(6).toList());
                } catch (_) {
                } finally {
                  if (ctx.mounted) {
                    setSheetState(() => loadingClients = false);
                  }
                }
              });
            }

            return Padding(
              padding: EdgeInsets.fromLTRB(
                16,
                14,
                16,
                MediaQuery.of(ctx).viewInsets.bottom + 14,
              ),
              child: SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      isEdit
                          ? 'Client & Livraison — ${existingSession.label}'
                          : 'Nouvelle Session Commandes',
                      style: const TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.bold,
                        color: Color(0xFF007572),
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      isEdit
                          ? 'Sélectionnez un client, sa localisation et le lieu de livraison (séparés).'
                          : 'Tous les champs sont optionnels (création rapide possible).',
                      style: const TextStyle(
                        fontSize: 11,
                        color: Color(0xFF64748B),
                      ),
                    ),
                    const SizedBox(height: 10),
                    // Recherche rapide d'un client existant
                    TextField(
                      controller: clientSearchCtrl,
                      decoration: InputDecoration(
                        labelText: 'Rechercher un client existant...',
                        prefixIcon: const Icon(Icons.person_search, size: 18),
                        suffixIcon: loadingClients
                            ? const Padding(
                                padding: EdgeInsets.all(10),
                                child: SizedBox(
                                  width: 14,
                                  height: 14,
                                  child: CircularProgressIndicator(strokeWidth: 2),
                                ),
                              )
                            : (clientSearchCtrl.text.isNotEmpty
                                ? IconButton(
                                    icon: const Icon(Icons.clear, size: 16),
                                    onPressed: () {
                                      clientSearchCtrl.clear();
                                      setSheetState(() => clientMatches = const []);
                                    },
                                  )
                                : null),
                        isDense: true,
                      ),
                      onChanged: runClientSearch,
                    ),
                    if (clientMatches.isNotEmpty) ...[
                      const SizedBox(height: 6),
                      Container(
                        constraints: const BoxConstraints(maxHeight: 140),
                        decoration: BoxDecoration(
                          color: const Color(0xFFF8FAFC),
                          border: Border.all(color: const Color(0xFFCBD5E1)),
                          borderRadius: BorderRadius.circular(8),
                        ),
                        child: ListView.separated(
                          shrinkWrap: true,
                          padding: EdgeInsets.zero,
                          itemCount: clientMatches.length,
                          separatorBuilder: (_, __) => const Divider(height: 1),
                          itemBuilder: (_, idx) {
                            final c = clientMatches[idx];
                            return InkWell(
                              onTap: () {
                                setSheetState(() {
                                  pickedClientId = c.clientId;
                                  nameCtrl.text = c.fullName;
                                  phoneCtrl.text = c.phone;
                                  clientAddrCtrl.text = c.address;
                                  saveAsNewClient = false;
                                  clientMatches = const [];
                                  clientSearchCtrl.clear();
                                });
                              },
                              child: Padding(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 10,
                                  vertical: 7,
                                ),
                                child: Row(
                                  children: [
                                    const Icon(
                                      Icons.person,
                                      size: 15,
                                      color: Color(0xFF007572),
                                    ),
                                    const SizedBox(width: 6),
                                    Expanded(
                                      child: Text(
                                        c.phone.isNotEmpty
                                            ? '${c.fullName}  •  ${c.phone}'
                                            : c.fullName,
                                        style: const TextStyle(
                                          fontSize: 12,
                                          fontWeight: FontWeight.w600,
                                        ),
                                        overflow: TextOverflow.ellipsis,
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            );
                          },
                        ),
                      ),
                    ],
                    const SizedBox(height: 10),
                    TextField(
                      controller: nameCtrl,
                      decoration: InputDecoration(
                        labelText: 'Nom du client (optionnel)',
                        prefixIcon: const Icon(Icons.person_outline, size: 18),
                        suffixIcon: pickedClientId != null
                            ? const Tooltip(
                                message: 'Client enregistré',
                                child: Icon(
                                  Icons.verified,
                                  size: 16,
                                  color: Color(0xFF007572),
                                ),
                              )
                            : null,
                        isDense: true,
                      ),
                      textInputAction: TextInputAction.next,
                      onChanged: (_) {
                        if (pickedClientId != null) {
                          setSheetState(() => pickedClientId = null);
                        } else {
                          setSheetState(() {});
                        }
                      },
                    ),
                    const SizedBox(height: 8),
                    TextField(
                      controller: phoneCtrl,
                      keyboardType: TextInputType.phone,
                      decoration: const InputDecoration(
                        labelText: 'N° Téléphone (optionnel)',
                        prefixIcon: Icon(Icons.phone_outlined, size: 18),
                        isDense: true,
                      ),
                      textInputAction: TextInputAction.next,
                    ),
                    if (pickedClientId == null &&
                        nameCtrl.text.trim().isNotEmpty) ...[
                      const SizedBox(height: 4),
                      CheckboxListTile(
                        dense: true,
                        contentPadding: EdgeInsets.zero,
                        controlAffinity: ListTileControlAffinity.leading,
                        activeColor: const Color(0xFF007572),
                        value: saveAsNewClient,
                        onChanged: (v) =>
                            setSheetState(() => saveAsNewClient = v ?? false),
                        title: const Text(
                          'Ajouter ce client dans la base PC',
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                    ],
                    const SizedBox(height: 10),
                    // Section 1 : Localisation du client (dossier client)
                    const Row(
                      children: [
                        Icon(
                          Icons.home_outlined,
                          size: 15,
                          color: Color(0xFF0F766E),
                        ),
                        SizedBox(width: 5),
                        Expanded(
                          child: Text(
                            'Commune du client / بلدية العميل',
                            style: TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w700,
                              color: Color(0xFF0F766E),
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    JijelLocationField(
                      controller: clientAddrCtrl,
                      labelText: 'Commune du client / بلدية العميل',
                      communeOnly: true,
                      onSubmitted: (_) => setSheetState(() {}),
                    ),
                    const Divider(height: 18),
                    // Section 2 : Lieu de livraison de la commande (indépendant)
                    Row(
                      children: [
                        const Icon(
                          Icons.local_shipping_outlined,
                          size: 15,
                          color: Color(0xFF007572),
                        ),
                        const SizedBox(width: 5),
                        const Expanded(
                          child: Text(
                            'Lieu de livraison / مكان توصيل الطلب',
                            style: TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w700,
                              color: Color(0xFF007572),
                            ),
                          ),
                        ),
                        ValueListenableBuilder<TextEditingValue>(
                          valueListenable: clientAddrCtrl,
                          builder: (_, val, __) {
                            final hasClientAddr = val.text.trim().isNotEmpty;
                            return TextButton.icon(
                              style: TextButton.styleFrom(
                                visualDensity: VisualDensity.compact,
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 6,
                                  vertical: 2,
                                ),
                                foregroundColor: const Color(0xFF007572),
                              ),
                              onPressed: hasClientAddr
                                  ? () {
                                      setSheetState(() {
                                        deliveryAddrCtrl.text =
                                            val.text.trim();
                                      });
                                    }
                                  : null,
                              icon: const Icon(Icons.copy, size: 13),
                              label: const Text(
                                'Même que client',
                                style: TextStyle(
                                  fontSize: 11,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            );
                          },
                        ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    JijelLocationField(
                      controller: deliveryAddrCtrl,
                      labelText: 'Lieu de livraison',
                      onSubmitted: (_) => Navigator.of(ctx).pop(true),
                    ),
                    const SizedBox(height: 14),
                    Row(
                      children: [
                        Expanded(
                          child: OutlinedButton(
                            onPressed: () => Navigator.of(ctx).pop(false),
                            child: const Text('Annuler'),
                          ),
                        ),
                        const SizedBox(width: 10),
                        Expanded(
                          flex: 2,
                          child: FilledButton(
                            onPressed: () => Navigator.of(ctx).pop(true),
                            style: FilledButton.styleFrom(
                              backgroundColor: const Color(0xFF007572),
                            ),
                            child: Text(
                              isEdit ? 'Enregistrer' : 'Créer la session',
                            ),
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            );
          },
        );
      },
    );

    clientDebounce?.cancel();
    final cName = nameCtrl.text.trim();
    final cPhone = phoneCtrl.text.trim();
    final cClientAddr = clientAddrCtrl.text.trim();
    final cDeliveryAddr = deliveryAddrCtrl.text.trim();
    nameCtrl.dispose();
    phoneCtrl.dispose();
    clientAddrCtrl.dispose();
    deliveryAddrCtrl.dispose();
    clientSearchCtrl.dispose();

    if (confirmed != true) return;

    int? finalClientId = pickedClientId;
    if (finalClientId == null && saveAsNewClient && cName.isNotEmpty) {
      setState(() => _submitting = true);
      try {
        final created = await widget.api.createOrderClient(
          name: cName,
          phone: cPhone,
          address: cClientAddr,
        );
        finalClientId = created.clientId;
      } catch (e) {
        if (mounted) {
          _setFeedback(
            e.toString().replaceFirst('Exception: ', ''),
            isError: true,
          );
        }
      } finally {
        if (mounted) setState(() => _submitting = false);
      }
    }

    if (isEdit) {
      setState(() => _submitting = true);
      try {
        final updated = await widget.api.updateOrderSessionClient(
          existingSession.sessionId,
          clientId: finalClientId,
          clientName: cName,
          clientPhone: cPhone,
          clientAddress: cClientAddr,
          deliveryAddress: cDeliveryAddr,
          actor: _actorName,
        );
        if (!mounted) return;
        HapticFeedback.mediumImpact();
        setState(() {
          _sessions = _sessions
              .map((s) => s.sessionId == updated.sessionId ? updated : s)
              .toList();
        });
        _setFeedback('Client et livraison mis à jour pour ${updated.label}.');
      } catch (e) {
        if (!mounted) return;
        _setFeedback(e.toString().replaceFirst('Exception: ', ''), isError: true);
      } finally {
        if (mounted) setState(() => _submitting = false);
      }
    } else {
      await _createSession(
        clientId: finalClientId,
        clientName: cName,
        clientPhone: cPhone,
        clientAddress: cClientAddr,
        deliveryAddress: cDeliveryAddr,
      );
    }
  }

  Future<void> _setSessionBondType(OrderSession session, String bondType) async {
    setState(() => _submitting = true);
    try {
      final updated = await widget.api.updateOrderSessionBondType(
        session.sessionId,
        bondType,
        actor: _actorName,
      );
      if (!mounted) return;
      setState(() {
        _sessions = _sessions
            .map((s) => s.sessionId == updated.sessionId ? updated : s)
            .toList();
      });
      _setFeedback('Type de bon défini : $bondType');
    } catch (e) {
      _setFeedback('Erreur type de bon : $e', isError: true);
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  Future<void> _setDeliveryMode(OrderSession session, bool withDelivery) async {
    if (!withDelivery) {
      setState(() => _submitting = true);
      try {
        final updated = await widget.api.updateOrderSessionDelivery(
          session.sessionId,
          deliveryDetails: null,
          actor: _actorName,
        );
        if (!mounted) return;
        setState(() {
          _sessions = _sessions
              .map((s) => s.sessionId == updated.sessionId ? updated : s)
              .toList();
        });
        _setFeedback('Livraison désactivée (Sans livraison).');
      } catch (e) {
        _setFeedback('Erreur mise à jour livraison: $e', isError: true);
      } finally {
        if (mounted) setState(() => _submitting = false);
      }
      return;
    }

    final existing = session.deliveryDetails ?? const <String, dynamic>{};
    String payer = (existing['delivery_cost_payer'] as String?) == 'MAGASIN'
        ? 'MAGASIN'
        : 'CLIENT';
    String schedType = switch (existing['delivery_schedule_type'] as String?) {
      'ON_CALL' => 'ON_CALL',
      'ON_STORE_CALL' => 'ON_STORE_CALL',
      _ => 'DATETIME',
    };
    DateTime pickedDate = DateTime.now();
    int pickedHour = DateTime.now().hour;
    final rawReq = existing['delivery_requested_at'] as String?;
    if (rawReq != null && rawReq.trim().isNotEmpty) {
      final parsed = DateTime.tryParse(rawReq.replaceFirst(' ', 'T'));
      if (parsed != null) {
        pickedDate = parsed;
        pickedHour = parsed.hour;
      }
    }
    final noteCtrl = TextEditingController(text: existing['note'] as String? ?? '');
    final existingDelivAddr = (existing['delivery_address'] as String? ?? '').trim();
    final dlgDeliveryAddrCtrl = TextEditingController(
      text: existingDelivAddr.isNotEmpty ? existingDelivAddr : session.deliveryAddress,
    );

    final confirmed = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDlg) => AlertDialog(
          title: const Text('Détails de la livraison'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'Frais de livraison à la charge de :',
                  style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
                ),
                const SizedBox(height: 6),
                Row(
                  children: [
                    Expanded(
                      child: ChoiceChip(
                        label: const Center(child: Text('Client')),
                        selected: payer == 'CLIENT',
                        onSelected: (_) => setDlg(() => payer = 'CLIENT'),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: ChoiceChip(
                        label: const Center(child: Text('Magasin')),
                        selected: payer == 'MAGASIN',
                        onSelected: (_) => setDlg(() => payer = 'MAGASIN'),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                Text(
                  trApp('Horaire de livraison :', 'موعد التوصيل :'),
                  style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
                ),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    ChoiceChip(
                      label: Text(
                        trApp('Date & Heure', 'تاريخ وساعة'),
                        style: const TextStyle(fontSize: 12),
                      ),
                      selected: schedType == 'DATETIME',
                      onSelected: (_) => setDlg(() => schedType = 'DATETIME'),
                    ),
                    ChoiceChip(
                      label: Text(
                        trApp('Sur appel client (حتى يتصل العميل)', 'حتى يتصل العميل'),
                        style: const TextStyle(fontSize: 12),
                      ),
                      selected: schedType == 'ON_CALL',
                      onSelected: (_) => setDlg(() => schedType = 'ON_CALL'),
                    ),
                    ChoiceChip(
                      label: Text(
                        trApp('Appel magasin (حتى يتصل المحل)', 'حتى يتصل المحل'),
                        style: const TextStyle(fontSize: 12),
                      ),
                      selected: schedType == 'ON_STORE_CALL',
                      onSelected: (_) => setDlg(() => schedType = 'ON_STORE_CALL'),
                    ),
                  ],
                ),
                if (schedType == 'DATETIME') ...[
                  const SizedBox(height: 6),
                  Row(
                    children: [
                      Expanded(
                        child: OutlinedButton.icon(
                          icon: const Icon(Icons.calendar_today, size: 16),
                          label: Text(
                            '${pickedDate.year}-${pickedDate.month.toString().padLeft(2, '0')}-${pickedDate.day.toString().padLeft(2, '0')}',
                          ),
                          onPressed: () async {
                            final d = await showDatePicker(
                              context: ctx,
                              initialDate: pickedDate,
                              firstDate: DateTime(2024),
                              lastDate: DateTime(2035),
                            );
                            if (d != null) setDlg(() => pickedDate = d);
                          },
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: OutlinedButton.icon(
                          icon: const Icon(Icons.access_time, size: 16),
                          label: Text(
                            '${pickedHour.toString().padLeft(2, '0')}:00',
                          ),
                          onPressed: () async {
                            final h = await showDialog<int>(
                              context: ctx,
                              builder: (hCtx) => AlertDialog(
                                title: const Text(
                                  'Choisir l’heure / اختر الساعة',
                                  style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                                ),
                                content: SizedBox(
                                  width: 290,
                                  child: GridView.count(
                                    shrinkWrap: true,
                                    crossAxisCount: 6,
                                    mainAxisSpacing: 6,
                                    crossAxisSpacing: 6,
                                    childAspectRatio: 1.05,
                                    children: List.generate(24, (hour) {
                                      final isSel = hour == pickedHour;
                                      return InkWell(
                                        borderRadius: BorderRadius.circular(8),
                                        onTap: () => Navigator.of(hCtx).pop(hour),
                                        child: Container(
                                          alignment: Alignment.center,
                                          decoration: BoxDecoration(
                                            color: isSel
                                                ? const Color(0xFF007572)
                                                : const Color(0xFFF8FAFC),
                                            borderRadius: BorderRadius.circular(8),
                                            border: Border.all(
                                              color: isSel
                                                  ? const Color(0xFF007572)
                                                  : const Color(0xFFCBD5E1),
                                            ),
                                          ),
                                          child: Text(
                                            '$hour',
                                            style: TextStyle(
                                              fontSize: 14,
                                              fontWeight: FontWeight.w700,
                                              color: isSel
                                                  ? Colors.white
                                                  : const Color(0xFF0F172A),
                                            ),
                                          ),
                                        ),
                                      );
                                    }),
                                  ),
                                ),
                              ),
                            );
                            if (h != null) setDlg(() => pickedHour = h);
                          },
                        ),
                      ),
                    ],
                  ),
                ],
                const SizedBox(height: 12),
                Row(
                  children: [
                    const Expanded(
                      child: Text(
                        'Lieu de livraison (مكان توصيل الطلب) :',
                        style: TextStyle(fontWeight: FontWeight.w700, fontSize: 12.5),
                      ),
                    ),
                    if (session.clientAddress.trim().isNotEmpty)
                      TextButton(
                        style: TextButton.styleFrom(
                          visualDensity: VisualDensity.compact,
                          padding: const EdgeInsets.symmetric(horizontal: 6),
                        ),
                        onPressed: () {
                          setDlg(() {
                            dlgDeliveryAddrCtrl.text = session.clientAddress.trim();
                          });
                        },
                        child: const Text(
                          'Même que client',
                          style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700),
                        ),
                      ),
                  ],
                ),
                const SizedBox(height: 6),
                JijelLocationField(
                  controller: dlgDeliveryAddrCtrl,
                  labelText: 'Lieu de livraison',
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: noteCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Remarque (optionnel)',
                    isDense: true,
                  ),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(),
              child: const Text('Annuler'),
            ),
            FilledButton(
              onPressed: () {
                final dStr =
                    '${pickedDate.year}-${pickedDate.month.toString().padLeft(2, '0')}-${pickedDate.day.toString().padLeft(2, '0')}';
                final tStr = '${pickedHour.toString().padLeft(2, '0')}:00';
                final reqDisp = switch (schedType) {
                  'ON_CALL' => trApp('Sur appel client', 'حتى يتصل العميل'),
                  'ON_STORE_CALL' => trApp('Appel magasin', 'حتى يتصل المحل'),
                  _ => '$dStr $tStr',
                };
                Navigator.of(ctx).pop({
                  'delivery_mode': 'WITH_DELIVERY',
                  'delivery_cost_payer': payer,
                  'delivery_schedule_type': schedType,
                  'delivery_requested_at': schedType == 'DATETIME' ? '$dStr $tStr:00' : null,
                  'delivery_requested_display': reqDisp,
                  'delivery_address': dlgDeliveryAddrCtrl.text.trim(),
                  'note': noteCtrl.text.trim(),
                });
              },
              child: const Text('Confirmer'),
            ),
          ],
        ),
      ),
    );
    noteCtrl.dispose();
    dlgDeliveryAddrCtrl.dispose();

    if (confirmed == null) return;
    setState(() => _submitting = true);
    try {
      final updated = await widget.api.updateOrderSessionDelivery(
        session.sessionId,
        deliveryDetails: confirmed,
        actor: _actorName,
      );
      if (!mounted) return;
      setState(() {
        _sessions = _sessions
            .map((s) => s.sessionId == updated.sessionId ? updated : s)
            .toList();
      });
      _setFeedback('Livraison configurée : ${updated.deliverySummary}');
    } catch (e) {
      _setFeedback('Erreur mise à jour livraison: $e', isError: true);
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  void _onSearchChanged(String value) {
    _searchDebounce?.cancel();
    final q = value.trim();
    if (q.isEmpty) {
      setState(() => _searchResults = const []);
      return;
    }
    _searchDebounce = Timer(const Duration(milliseconds: 250), () {
      unawaited(_searchCatalog(q));
    });
  }

  Future<void> _searchCatalog(String q) async {
    if (!widget.connected || q.isEmpty) return;
    setState(() => _searching = true);
    try {
      final list = await widget.api.searchOrderCatalog(search: q, limit: 15);
      if (!mounted) return;
      setState(() => _searchResults = list);
    } catch (_) {
    } finally {
      if (mounted) setState(() => _searching = false);
    }
  }

  Future<void> _submitInputOrBarcode([String? raw]) async {
    final text = (raw ?? _inputController.text).trim();
    if (text.isEmpty) return;
    await _addItem(barcode: text);
  }

  Future<void> _addItem({int? productId, String? barcode}) async {
    if (!widget.connected) {
      _setFeedback('Connectez d’abord le téléphone au serveur PC.', isError: true);
      return;
    }
    String? sid = _selectedSessionId;
    if (sid == null) {
      await _createSession();
      sid = _selectedSessionId;
      if (sid == null) return;
    }

    setState(() => _submitting = true);
    try {
      final updated = await widget.api.addOrderSessionItem(
        sid,
        productId: productId,
        barcode: barcode,
        quantity: _qty,
        addedBy: _actorName,
      );
      if (!mounted) return;
      HapticFeedback.mediumImpact();
      _inputController.clear();
      setState(() {
        _qty = 1;
        _searchResults = const [];
        _sessions = _sessions
            .map((s) => s.sessionId == updated.sessionId ? updated : s)
            .toList();
      });
      _setFeedback('Ajouté à ${updated.label} (${updated.itemCount} art.)');
    } catch (e) {
      if (!mounted) return;
      HapticFeedback.heavyImpact();
      _setFeedback(e.toString().replaceFirst('Exception: ', ''), isError: true);
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  Future<void> _changeCartQty(OrderSessionItem item, int delta) async {
    final sid = _selectedSessionId;
    if (sid == null || _submitting) return;
    setState(() => _submitting = true);
    try {
      final updated = await widget.api.updateOrderSessionItemQty(
        sid,
        productId: item.productId,
        delta: delta,
        actor: _actorName,
      );
      if (!mounted) return;
      HapticFeedback.selectionClick();
      setState(() {
        _sessions = _sessions
            .map((s) => s.sessionId == updated.sessionId ? updated : s)
            .toList();
      });
    } catch (e) {
      if (!mounted) return;
      _setFeedback(e.toString().replaceFirst('Exception: ', ''), isError: true);
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  Future<void> _editCartItemPrice(OrderSessionItem item) async {
    final sid = _selectedSessionId;
    if (sid == null || _submitting) return;
    final ctrl = TextEditingController(
      text: item.unitPriceTtc == item.unitPriceTtc.roundToDouble()
          ? item.unitPriceTtc.toStringAsFixed(0)
          : item.unitPriceTtc.toStringAsFixed(2),
    );
    ctrl.selection = TextSelection(baseOffset: 0, extentOffset: ctrl.text.length);

    final newPrice = await showDialog<double>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(
          item.name,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(fontSize: 15, fontWeight: FontWeight.bold),
        ),
        content: TextField(
          controller: ctrl,
          autofocus: true,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: const InputDecoration(
            labelText: 'Prix unitaire (DA)',
            suffixText: 'DA',
            border: OutlineInputBorder(),
          ),
          onSubmitted: (val) {
            final parsed = double.tryParse(val.trim().replaceAll(',', '.'));
            if (parsed != null) Navigator.of(ctx).pop(parsed);
          },
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('Annuler'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: const Color(0xFF007572),
            ),
            onPressed: () {
              final parsed =
                  double.tryParse(ctrl.text.trim().replaceAll(',', '.'));
              if (parsed != null) Navigator.of(ctx).pop(parsed);
            },
            child: const Text('Appliquer'),
          ),
        ],
      ),
    );
    ctrl.dispose();
    if (newPrice == null || !mounted) return;

    setState(() => _submitting = true);
    try {
      final updated = await widget.api.updateOrderSessionItemPrice(
        sid,
        productId: item.productId,
        unitPrice: newPrice,
        actor: _actorName,
      );
      if (!mounted) return;
      HapticFeedback.selectionClick();
      setState(() {
        _sessions = _sessions
            .map((s) => s.sessionId == updated.sessionId ? updated : s)
            .toList();
      });
      _setFeedback(
        'Prix mis à jour : ${item.name} → ${newPrice.toStringAsFixed(0)} DA',
      );
    } catch (e) {
      if (!mounted) return;
      _setFeedback(e.toString().replaceFirst('Exception: ', ''), isError: true);
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final active = _activeSession;

    return Column(
      children: [
        // 1. Barre horizontale des sessions (changement en 1 clic + création en 1 clic)
        Container(
          color: Colors.white,
          padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
          child: Row(
            children: [
              FilledButton.icon(
                onPressed: (!widget.connected || _submitting)
                    ? null
                    : () => _promptSessionClientSheet(),
                style: FilledButton.styleFrom(
                  backgroundColor: const Color(0xFF007572),
                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(10),
                  ),
                ),
                icon: const Icon(Icons.add, size: 18),
                label: const Text(
                  'Nouvelle',
                  style: TextStyle(fontWeight: FontWeight.bold, fontSize: 13),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: SizedBox(
                  height: 38,
                  child: _sessions.isEmpty
                      ? Align(
                          alignment: Alignment.centerLeft,
                          child: Text(
                            widget.connected
                                ? 'Aucune session — touchez + Nouvelle'
                                : 'Hors ligne',
                            style: const TextStyle(
                              fontSize: 12,
                              color: Color(0xFF64748B),
                            ),
                          ),
                        )
                      : ListView.separated(
                          scrollDirection: Axis.horizontal,
                          itemCount: _sessions.length,
                          separatorBuilder: (_, __) => const SizedBox(width: 6),
                          itemBuilder: (_, idx) {
                            final s = _sessions[idx];
                            final selected = s.sessionId == _selectedSessionId;
                            final markedForDelete =
                                s.sessionId == _deleteTargetSessionId;
                            return GestureDetector(
                              onLongPress: _submitting
                                  ? null
                                  : () {
                                      HapticFeedback.heavyImpact();
                                      setState(() {
                                        _deleteTargetSessionId =
                                            markedForDelete ? null : s.sessionId;
                                      });
                                    },
                              child: ChoiceChip(
                                selected: selected && !markedForDelete,
                                onSelected: (_) {
                                  setState(() {
                                    _selectedSessionId = s.sessionId;
                                    _deleteTargetSessionId = null;
                                    _feedback = null;
                                  });
                                },
                                showCheckmark: false,
                                selectedColor: const Color(0xFF007572),
                                backgroundColor: markedForDelete
                                    ? const Color(0xFFFEE2E2)
                                    : const Color(0xFFF1F5F9),
                                side: BorderSide(
                                  color: markedForDelete
                                      ? const Color(0xFFDC2626)
                                      : (selected
                                          ? const Color(0xFF007572)
                                          : const Color(0xFFCBD5E1)),
                                  width: markedForDelete ? 1.5 : 1,
                                ),
                                label: Row(
                                  mainAxisSize: MainAxisSize.min,
                                  children: [
                                    Text(
                                      s.label,
                                      style: TextStyle(
                                        fontSize: 12,
                                        fontWeight: FontWeight.w600,
                                        color: markedForDelete
                                            ? const Color(0xFFB91C1C)
                                            : (selected
                                                ? Colors.white
                                                : const Color(0xFF1E293B)),
                                      ),
                                    ),
                                    const SizedBox(width: 6),
                                    if (markedForDelete)
                                      InkWell(
                                        onTap: _submitting
                                            ? null
                                            : () => _deleteSession(s),
                                        child: const Icon(
                                          Icons.delete_forever,
                                          size: 18,
                                          color: Color(0xFFDC2626),
                                        ),
                                      )
                                    else
                                      Container(
                                        padding: const EdgeInsets.symmetric(
                                          horizontal: 6,
                                          vertical: 1,
                                        ),
                                        decoration: BoxDecoration(
                                          color: selected
                                              ? Colors.white
                                                  .withValues(alpha: 0.25)
                                              : const Color(0xFFE2E8F0),
                                          borderRadius:
                                              BorderRadius.circular(10),
                                        ),
                                        child: Text(
                                          '${s.itemCount}',
                                          style: TextStyle(
                                            fontSize: 11,
                                            fontWeight: FontWeight.bold,
                                            color: selected
                                                ? Colors.white
                                                : const Color(0xFF334155),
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
              ),
              IconButton(
                onPressed: (!widget.connected || _loadingSessions)
                    ? null
                    : () => _refreshSessions(),
                icon: _loadingSessions
                    ? const SizedBox(
                        width: 18,
                        height: 18,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.sync, size: 20),
                tooltip: 'Actualiser les sessions',
              ),
            ],
          ),
        ),
        const Divider(height: 1),

        // Barre de confirmation de suppression affichée lors d'un appui long sur une session
        if (_deleteTargetSessionId != null &&
            _sessions.any((s) => s.sessionId == _deleteTargetSessionId))
          Builder(
            builder: (_) {
              final target = _sessions
                  .firstWhere((s) => s.sessionId == _deleteTargetSessionId);
              return Container(
                color: const Color(0xFFFEF2F2),
                padding:
                    const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                child: Row(
                  children: [
                    const Icon(
                      Icons.delete_outline,
                      size: 18,
                      color: Color(0xFFDC2626),
                    ),
                    const SizedBox(width: 6),
                    Expanded(
                      child: Text(
                        'Supprimer « ${target.label} » (PC + Mobile) ?',
                        style: const TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                          color: Color(0xFF991B1B),
                        ),
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                    TextButton(
                      style: TextButton.styleFrom(
                        visualDensity: VisualDensity.compact,
                      ),
                      onPressed: () =>
                          setState(() => _deleteTargetSessionId = null),
                      child: const Text('Annuler'),
                    ),
                    const SizedBox(width: 4),
                    FilledButton.icon(
                      style: FilledButton.styleFrom(
                        backgroundColor: const Color(0xFFDC2626),
                        visualDensity: VisualDensity.compact,
                        padding: const EdgeInsets.symmetric(horizontal: 10),
                      ),
                      onPressed:
                          _submitting ? null : () => _deleteSession(target),
                      icon: const Icon(Icons.delete_forever, size: 16),
                      label: const Text(
                        'Supprimer',
                        style: TextStyle(fontSize: 12),
                      ),
                    ),
                  ],
                ),
              );
            },
          ),

        // 2. Zone principale : Scan / Recherche rapide + Panier de la session active
        Expanded(
          child: ListView(
            padding: const EdgeInsets.all(12),
            children: [
              // Carte de scan & recherche rapide
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: TextField(
                              controller: _inputController,
                              focusNode: _inputFocus,
                              decoration: InputDecoration(
                                hintText: 'Scanner ou chercher (Nom, Réf, Code)...',
                                isDense: true,
                                prefixIcon: const Icon(Icons.search, size: 20),
                                suffixIcon: _inputController.text.isNotEmpty
                                    ? IconButton(
                                        icon: const Icon(Icons.clear, size: 18),
                                        onPressed: () {
                                          _inputController.clear();
                                          setState(() => _searchResults = const []);
                                        },
                                      )
                                    : null,
                              ),
                              onChanged: _onSearchChanged,
                              onSubmitted: _submitInputOrBarcode,
                            ),
                          ),
                          const SizedBox(width: 8),
                          IconButton.filled(
                            onPressed: () =>
                                setState(() => _cameraOpen = !_cameraOpen),
                            style: IconButton.styleFrom(
                              backgroundColor: _cameraOpen
                                  ? const Color(0xFFC0392B)
                                  : const Color(0xFF007572),
                              shape: RoundedRectangleBorder(
                                borderRadius: BorderRadius.circular(8),
                              ),
                            ),
                            icon: Icon(
                              _cameraOpen ? Icons.close : Icons.qr_code_scanner,
                              color: Colors.white,
                            ),
                            tooltip: 'Scanner caméra',
                          ),
                        ],
                      ),
                      const SizedBox(height: 8),
                      Row(
                        children: [
                          const Text(
                            'Quantité :',
                            style: TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w600,
                              color: Color(0xFF475569),
                            ),
                          ),
                          const SizedBox(width: 8),
                          Container(
                            decoration: BoxDecoration(
                              color: const Color(0xFFF1F5F9),
                              borderRadius: BorderRadius.circular(8),
                              border: Border.all(color: const Color(0xFFCBD5E1)),
                            ),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                InkWell(
                                  onTap: _qty > 1
                                      ? () => setState(() => _qty--)
                                      : null,
                                  child: const Padding(
                                    padding: EdgeInsets.symmetric(
                                      horizontal: 10,
                                      vertical: 5,
                                    ),
                                    child: Icon(Icons.remove, size: 16),
                                  ),
                                ),
                                Padding(
                                  padding: const EdgeInsets.symmetric(
                                    horizontal: 8,
                                  ),
                                  child: Text(
                                    '$_qty',
                                    style: const TextStyle(
                                      fontWeight: FontWeight.bold,
                                      fontSize: 14,
                                    ),
                                  ),
                                ),
                                InkWell(
                                  onTap: () => setState(() => _qty++),
                                  child: const Padding(
                                    padding: EdgeInsets.symmetric(
                                      horizontal: 10,
                                      vertical: 5,
                                    ),
                                    child: Icon(Icons.add, size: 16),
                                  ),
                                ),
                              ],
                            ),
                          ),
                          const Spacer(),
                          if (_searching)
                            const SizedBox(
                              width: 16,
                              height: 16,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          else if (_inputController.text.trim().isNotEmpty)
                            FilledButton.tonal(
                              onPressed: (!widget.connected || _submitting)
                                  ? null
                                  : () => _submitInputOrBarcode(),
                              child: const Text('Ajouter Code'),
                            ),
                        ],
                      ),
                      if (_cameraOpen) ...[
                        const SizedBox(height: 10),
                        SizedBox(
                          height: 190,
                          child: ScannerCameraWidget(
                            onCodeDetected: (code) {
                              setState(() => _cameraOpen = false);
                              unawaited(_addItem(barcode: code));
                            },
                            onClose: () => setState(() => _cameraOpen = false),
                          ),
                        ),
                      ],
                      if (_searchResults.isNotEmpty) ...[
                        const Divider(height: 18),
                        ..._searchResults.map(
                          (p) => ListTile(
                            dense: true,
                            contentPadding: EdgeInsets.zero,
                            title: Text(
                              p.productName,
                              style: const TextStyle(
                                fontWeight: FontWeight.w600,
                                fontSize: 13,
                              ),
                            ),
                            subtitle: Text(
                              'Réf: ${p.ref}  •  Dispo: ${p.availableQty}',
                              style: TextStyle(
                                fontSize: 11,
                                fontWeight: p.availableQty < 0 ? FontWeight.w700 : FontWeight.normal,
                                color: p.availableQty < 0 ? const Color(0xFFDC2626) : null,
                              ),
                            ),
                            trailing: FilledButton(
                              onPressed: _submitting
                                  ? null
                                  : () => _addItem(productId: p.productId),
                              style: FilledButton.styleFrom(
                                backgroundColor: const Color(0xFF007572),
                                visualDensity: VisualDensity.compact,
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 12,
                                ),
                              ),
                              child: const Text('+'),
                            ),
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),

              if (_feedback != null) ...[
                const SizedBox(height: 8),
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 12,
                    vertical: 8,
                  ),
                  decoration: BoxDecoration(
                    color: _feedbackIsError
                        ? const Color(0xFFFEE2E2)
                        : const Color(0xFFE6F4F1),
                    borderRadius: BorderRadius.circular(8),
                    border: Border.all(
                      color: _feedbackIsError
                          ? const Color(0xFFFCA5A5)
                          : const Color(0xFF99F6E4),
                    ),
                  ),
                  child: Row(
                    children: [
                      Icon(
                        _feedbackIsError
                            ? Icons.error_outline
                            : Icons.check_circle_outline,
                        size: 16,
                        color: _feedbackIsError
                            ? const Color(0xFFB91C1C)
                            : const Color(0xFF007572),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          _feedback!,
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                            color: _feedbackIsError
                                ? const Color(0xFFB91C1C)
                                : const Color(0xFF005A57),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ],

              const SizedBox(height: 10),

              if (active != null) ...[
                _buildCompactOptionsBar(active),
                const SizedBox(height: 8),
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                '${active.label}  •  ${active.itemCount} article(s)',
                                style: const TextStyle(
                                  fontWeight: FontWeight.bold,
                                  fontSize: 14,
                                  color: Color(0xFF0F172A),
                                ),
                              ),
                            ),
                            Text(
                              '${active.totalTtc.toStringAsFixed(0)} DA',
                              style: const TextStyle(
                                fontWeight: FontWeight.bold,
                                fontSize: 15,
                                color: Color(0xFF007572),
                              ),
                            ),
                          ],
                        ),
                        if (active.clientPhone.isNotEmpty ||
                            active.clientAddress.isNotEmpty ||
                            active.deliveryAddress.isNotEmpty) ...[
                          const SizedBox(height: 4),
                          Text(
                            [
                              if (active.clientPhone.isNotEmpty) active.clientPhone,
                              if (active.clientAddress.isNotEmpty) active.clientAddress,
                              if (active.deliveryAddress.isNotEmpty) 'Livr: ${active.deliveryAddress}',
                            ].join(' • '),
                            style: const TextStyle(
                              fontSize: 11.5,
                              color: Color(0xFF64748B),
                              fontWeight: FontWeight.w500,
                            ),
                          ),
                        ],
                        const Divider(height: 14),
                        if (active.items.isEmpty)
                          const Padding(
                            padding: EdgeInsets.symmetric(vertical: 12),
                            child: Center(
                              child: Text(
                                'Session vide — scannez ou recherchez un produit.',
                                style: TextStyle(
                                  fontSize: 12,
                                  color: Color(0xFF94A3B8),
                                ),
                              ),
                            ),
                          )
                        else
                          ...active.items.map(
                            (it) => Padding(
                              padding: const EdgeInsets.symmetric(vertical: 4),
                              child: Row(
                                children: [
                                  Expanded(
                                    child: Column(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.start,
                                      children: [
                                        Text(
                                          it.name,
                                          style: const TextStyle(
                                            fontWeight: FontWeight.w600,
                                            fontSize: 13,
                                          ),
                                        ),
                                        const SizedBox(height: 2),
                                        Wrap(
                                          spacing: 6,
                                          runSpacing: 2,
                                          crossAxisAlignment:
                                              WrapCrossAlignment.center,
                                          children: [
                                            Text(
                                              'Réf: ${it.ref}',
                                              style: const TextStyle(
                                                fontSize: 11,
                                                color: Color(0xFF64748B),
                                              ),
                                            ),
                                            InkWell(
                                              onTap: _submitting
                                                  ? null
                                                  : () =>
                                                      _editCartItemPrice(it),
                                              borderRadius:
                                                  BorderRadius.circular(6),
                                              child: Container(
                                                padding:
                                                    const EdgeInsets.symmetric(
                                                  horizontal: 6,
                                                  vertical: 2,
                                                ),
                                                decoration: BoxDecoration(
                                                  color:
                                                      const Color(0xFFF0FDFA),
                                                  borderRadius:
                                                      BorderRadius.circular(6),
                                                  border: Border.all(
                                                    color:
                                                        const Color(0xFF99F6E4),
                                                  ),
                                                ),
                                                child: Row(
                                                  mainAxisSize:
                                                      MainAxisSize.min,
                                                  children: [
                                                    Text(
                                                      '${it.unitPriceTtc.toStringAsFixed(0)} DA  (${it.lineTotal.toStringAsFixed(0)} DA)',
                                                      style: const TextStyle(
                                                        fontSize: 11,
                                                        fontWeight:
                                                            FontWeight.w700,
                                                        color:
                                                            Color(0xFF0F766E),
                                                      ),
                                                    ),
                                                    const SizedBox(width: 4),
                                                    const Icon(
                                                      Icons.edit_outlined,
                                                      size: 12,
                                                      color: Color(0xFF0F766E),
                                                    ),
                                                  ],
                                                ),
                                              ),
                                            ),
                                          ],
                                        ),
                                      ],
                                    ),
                                  ),
                                  IconButton(
                                    visualDensity: VisualDensity.compact,
                                    constraints: const BoxConstraints(),
                                    padding: const EdgeInsets.all(4),
                                    onPressed: _submitting
                                        ? null
                                        : () => _changeCartQty(it, -1),
                                    icon: const Icon(
                                      Icons.remove_circle_outline,
                                      size: 20,
                                      color: Color(0xFF475569),
                                    ),
                                  ),
                                  Padding(
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: 4,
                                    ),
                                    child: Text(
                                      '${it.quantity}',
                                      style: const TextStyle(
                                        fontWeight: FontWeight.bold,
                                        fontSize: 14,
                                      ),
                                    ),
                                  ),
                                  IconButton(
                                    visualDensity: VisualDensity.compact,
                                    constraints: const BoxConstraints(),
                                    padding: const EdgeInsets.all(4),
                                    onPressed: _submitting
                                        ? null
                                        : () => _changeCartQty(it, 1),
                                    icon: const Icon(
                                      Icons.add_circle_outline,
                                      size: 20,
                                      color: Color(0xFF007572),
                                    ),
                                  ),
                                  const SizedBox(width: 4),
                                  IconButton(
                                    visualDensity: VisualDensity.compact,
                                    constraints: const BoxConstraints(),
                                    padding: const EdgeInsets.all(4),
                                    tooltip: 'Supprimer du panier',
                                    onPressed: _submitting
                                        ? null
                                        : () =>
                                            _changeCartQty(it, -it.quantity),
                                    icon: const Icon(
                                      Icons.delete_outline,
                                      size: 20,
                                      color: Color(0xFFDC2626),
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
              ],
            ],
          ),
        ),
      ],
    );
  }

  Widget _buildCompactOptionsBar(OrderSession active) {
    final bondLabel = switch (active.selectedBondType) {
      'BON_CREDIT' => trApp('Crédit', 'بالآجل'),
      'BON_LIVRAISON' => trApp('Livraison', 'عند التوصيل'),
      'BON_VERSEMENT' => trApp('Versement', 'دفعة'),
      _ => trApp('Paiement complet', 'دفع كامل'),
    };
    final delivLabel = active.isWithDelivery
        ? (active.deliverySummary.isNotEmpty
            ? active.deliverySummary
            : trApp('Avec livraison', 'مع توصيل'))
        : trApp('Sans livraison', 'بدون توصيل');
    final clientLabel = active.clientName.trim().isNotEmpty
        ? active.clientName.trim()
        : trApp('Client', 'زبون جديد');
    final enabled = widget.connected && !_submitting;

    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: Row(
        children: [
          _optionPill(
            icon: Icons.person_outline,
            label: clientLabel,
            highlighted: active.clientName.trim().isNotEmpty,
            onTap: enabled ? () => _promptSessionClientSheet(existingSession: active) : null,
          ),
          const SizedBox(width: 8),
          _optionPill(
            icon: Icons.local_shipping_outlined,
            label: delivLabel,
            highlighted: active.isWithDelivery,
            onTap: enabled ? () => _openDeliveryPicker(active) : null,
          ),
          const SizedBox(width: 8),
          _optionPill(
            icon: Icons.receipt_long_outlined,
            label: bondLabel,
            highlighted: active.selectedBondType != 'BON_C',
            onTap: enabled ? () => _openBondTypePicker(active) : null,
          ),
        ],
      ),
    );
  }

  Widget _optionPill({
    required IconData icon,
    required String label,
    required bool highlighted,
    VoidCallback? onTap,
  }) {
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(20),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
        decoration: BoxDecoration(
          color: highlighted ? const Color(0xFFE6F4F1) : Colors.white,
          borderRadius: BorderRadius.circular(20),
          border: Border.all(
            color: highlighted ? const Color(0xFF007572) : const Color(0xFFCBD5E1),
          ),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(
              icon,
              size: 15,
              color: highlighted ? const Color(0xFF007572) : const Color(0xFF475569),
            ),
            const SizedBox(width: 6),
            Text(
              label,
              style: TextStyle(
                fontSize: 12,
                fontWeight: FontWeight.w700,
                color: highlighted ? const Color(0xFF005A57) : const Color(0xFF334155),
              ),
            ),
            const SizedBox(width: 2),
            Icon(
              Icons.keyboard_arrow_down,
              size: 16,
              color: highlighted ? const Color(0xFF007572) : const Color(0xFF64748B),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _openDeliveryPicker(OrderSession active) async {
    if (!active.isWithDelivery) {
      await _setDeliveryMode(active, true);
      return;
    }
    final action = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: const Icon(Icons.edit_calendar_outlined, color: Color(0xFF007572)),
              title: const Text('Modifier livraison (Date / Heure / Lieu)'),
              onTap: () => Navigator.of(ctx).pop('edit'),
            ),
            ListTile(
              leading: const Icon(Icons.close, color: Color(0xFFDC2626)),
              title: const Text('Sans livraison'),
              onTap: () => Navigator.of(ctx).pop('off'),
            ),
          ],
        ),
      ),
    );
    if (action == 'edit') {
      await _setDeliveryMode(active, true);
    } else if (action == 'off') {
      await _setDeliveryMode(active, false);
    }
  }

  Future<void> _openBondTypePicker(OrderSession active) async {
    final chosen = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Padding(
              padding: EdgeInsets.fromLTRB(16, 0, 16, 8),
              child: Align(
                alignment: Alignment.centerLeft,
                child: Text(
                  'Type de Bon',
                  style: TextStyle(fontSize: 15, fontWeight: FontWeight.bold),
                ),
              ),
            ),
            for (final opt in const [
              ('BON_C', 'Paiement complet', Icons.payments_outlined),
              ('BON_CREDIT', 'Crédit', Icons.credit_score_outlined),
              ('BON_LIVRAISON', 'Livraison', Icons.local_shipping_outlined),
              ('BON_VERSEMENT', 'Versement', Icons.account_balance_wallet_outlined),
            ])
              ListTile(
                leading: Icon(
                  opt.$3,
                  color: active.selectedBondType == opt.$1
                      ? const Color(0xFF007572)
                      : const Color(0xFF475569),
                ),
                title: Text(
                  opt.$2,
                  style: TextStyle(
                    fontWeight: active.selectedBondType == opt.$1
                        ? FontWeight.bold
                        : FontWeight.w500,
                  ),
                ),
                trailing: active.selectedBondType == opt.$1
                    ? const Icon(Icons.check_circle, color: Color(0xFF007572))
                    : null,
                onTap: () => Navigator.of(ctx).pop(opt.$1),
              ),
            const SizedBox(height: 8),
          ],
        ),
      ),
    );
    if (chosen != null && chosen != active.selectedBondType) {
      await _setSessionBondType(active, chosen);
    }
  }
}
