// mobile_inventory_scanner/lib/main.dart

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api_client.dart';
import 'app_locale.dart';
import 'models.dart';
import 'views/auth_dialog.dart';
import 'views/dispatch_sortie_view.dart';
import 'views/order_sessions_view.dart';
import 'views/remote_scanner_view.dart';

void main() {
  runApp(const ModernStockApp());
}

class ModernStockApp extends StatelessWidget {
  const ModernStockApp({super.key});

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<String>(
      valueListenable: appLangNotifier,
      builder: (context, lang, _) {
        return MaterialApp(
          title: 'stocklamEM',
          debugShowCheckedModeBanner: false,
          builder: (context, child) {
            return Directionality(
              textDirection: lang == 'ar' ? TextDirection.rtl : TextDirection.ltr,
              child: child ?? const SizedBox.shrink(),
            );
          },
          theme: ThemeData(
            colorScheme: ColorScheme.fromSeed(
              seedColor: const Color(0xFF007572),
              primary: const Color(0xFF007572),
            ),
            useMaterial3: true,
            inputDecorationTheme: const InputDecorationTheme(
              border: OutlineInputBorder(borderRadius: BorderRadius.all(Radius.circular(8))),
            ),
            cardTheme: const CardThemeData(
              elevation: 0,
              margin: EdgeInsets.zero,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.all(Radius.circular(10)),
                side: BorderSide(color: Color(0xFFE2E8F0)),
              ),
            ),
          ),
          home: const ScannerHomePage(),
        );
      },
    );
  }
}

class ScannerHomePage extends StatefulWidget {
  const ScannerHomePage({super.key});

  @override
  State<ScannerHomePage> createState() => _ScannerHomePageState();
}

class _ScannerHomePageState extends State<ScannerHomePage> {
  static const serverKey = 'modernstock_server_url';

  final TextEditingController serverController = TextEditingController();
  int _currentTabIndex = 0;

  List<DesktopDevice> discoveredDevices = const [];
  List<ScanEntry> recentScans = const [];
  DesktopDevice? selectedDevice;
  AuthUser? currentUser;
  SavedAccount? activeSavedAccount;
  List<SavedAccount> savedAccounts = const [];

  String status = 'Recherchez ou sélectionnez un ordinateur StockLam.';
  bool loading = false;
  bool discovering = false;
  bool connected = false;
  bool settingsOpen = false;

  ApiClient get api => ApiClient(baseUrl: serverController.text);

  @override
  void initState() {
    super.initState();
    unawaited(_loadSettings());
  }

  @override
  void dispose() {
    serverController.dispose();
    super.dispose();
  }

  Future<void> _loadSettings() async {
    final preferences = await SharedPreferences.getInstance();
    savedAccounts = await AccountStorage.loadSavedAccounts();
    final activeId = await AccountStorage.getActiveAccountId();

    if (activeId != null && savedAccounts.isNotEmpty) {
      final found = savedAccounts.where((a) => a.id == activeId).toList();
      if (found.isNotEmpty) {
        activeSavedAccount = found.first;
      }
    }

    final savedLang = preferences.getString('app_language');
    if (savedLang == 'ar' || savedLang == 'fr') {
      appLangNotifier.value = savedLang!;
    }

    final savedServer = preferences.getString(serverKey);
    if (!mounted) return;

    if (savedServer == null || savedServer.isEmpty) {
      setState(() => settingsOpen = true);
      return;
    }

    setState(() => serverController.text = savedServer);
    await checkServer(autoAuth: true);
  }

  Future<void> _setLanguage(String lang) async {
    appLangNotifier.value = lang;
    final preferences = await SharedPreferences.getInstance();
    await preferences.setString('app_language', lang);
    if (mounted) setState(() {});
  }

  Future<void> _saveSettings() async {
    final preferences = await SharedPreferences.getInstance();
    await preferences.setString(
      serverKey,
      cleanBaseUrl(serverController.text),
    );
  }

  bool _isPrivateIpv4(String ip) {
    final parts = ip.split('.');
    if (parts.length != 4) return false;
    final a = int.tryParse(parts[0]) ?? -1;
    final b = int.tryParse(parts[1]) ?? -1;
    if (a == 192 && b == 168) return true;
    if (a == 10) return true;
    if (a == 172 && b >= 16 && b <= 31) return true;
    return false;
  }

  Future<void> _probeHealthAt(
    String baseUrl,
    Map<String, DesktopDevice> found, {
    Duration timeout = const Duration(seconds: 2),
  }) async {
    final clean = cleanBaseUrl(baseUrl);
    if (clean.isEmpty) return;
    try {
      final health = await ApiClient(baseUrl: clean).health(timeout: timeout);
      if (health['app'] != 'StockLam') return;
      final host = Uri.tryParse(clean)?.host ?? clean;
      final id = '${health['device_id'] ?? clean}';
      found[id] = DesktopDevice(
        name: '${health['device_name'] ?? host}',
        id: id,
        baseUrl: clean,
      );
      if (mounted) {
        setState(() {
          discoveredDevices = _sortedDevices(found.values);
        });
      }
    } catch (_) {}
  }

  Future<void> _scanSubnetTcp(
    String prefix,
    String? ownIp,
    Map<String, DesktopDevice> found,
  ) async {
    final candidates = <String>[];
    for (var i = 1; i <= 254; i++) {
      final ip = '$prefix.$i';
      if (ip != ownIp) candidates.add(ip);
    }
    const batchSize = 32;
    for (var offset = 0; offset < candidates.length; offset += batchSize) {
      if (!mounted) return;
      final end = (offset + batchSize < candidates.length)
          ? offset + batchSize
          : candidates.length;
      final batch = candidates.sublist(offset, end);
      await Future.wait(
        batch.map((ip) async {
          Socket? sock;
          try {
            sock = await Socket.connect(
              ip,
              8787,
              timeout: const Duration(milliseconds: 350),
            );
            sock.destroy();
            await _probeHealthAt('http://$ip:8787', found);
          } catch (_) {
            sock?.destroy();
          }
        }),
      );
    }
  }

  Future<void> discoverDevices() async {
    if (discovering) return;
    setState(() {
      discovering = true;
      status = 'Recherche des ordinateurs StockLam sur le réseau...';
      settingsOpen = true;
    });

    RawDatagramSocket? socket;
    StreamSubscription<RawSocketEvent>? subscription;
    final found = <String, DesktopDevice>{};
    try {
      final savedClean = cleanBaseUrl(serverController.text);
      final savedHost = Uri.tryParse(savedClean)?.host ?? '';

      // 1. Collect local IPv4 interfaces prioritizing Wi-Fi and 192.168.x.x
      List<NetworkInterface> interfaces = const [];
      try {
        interfaces = await NetworkInterface.list(
          type: InternetAddressType.IPv4,
          includeLoopback: false,
        );
      } catch (_) {}

      final orderedInterfaces = [...interfaces]..sort((a, b) {
          int score(NetworkInterface ni) {
            final n = ni.name.toLowerCase();
            if (n.contains('wlan') || n.contains('wifi') || n.contains('wl')) {
              return 0;
            }
            if (ni.addresses.any((addr) => addr.address.startsWith('192.168.'))) {
              return 1;
            }
            return 2;
          }
          return score(a).compareTo(score(b));
        });

      final ownIpsByPrefix = <String, String>{};
      final udpTargets = <String>{};

      for (final ni in orderedInterfaces) {
        for (final address in ni.addresses) {
          final ip = address.address;
          final parts = ip.split('.');
          if (parts.length == 4) {
            final prefix = '${parts[0]}.${parts[1]}.${parts[2]}';
            udpTargets.add('$prefix.255');
            if (_isPrivateIpv4(ip)) {
              ownIpsByPrefix.putIfAbsent(prefix, () => ip);
            }
          }
        }
      }

      if (_isPrivateIpv4(savedHost)) {
        final parts = savedHost.split('.');
        udpTargets.add('${parts[0]}.${parts[1]}.${parts[2]}.255');
        udpTargets.add(savedHost);
      }
      udpTargets.add('255.255.255.255');

      // Immediately check saved server URL if configured
      final initialProbe = savedClean.isNotEmpty
          ? _probeHealthAt(savedClean, found, timeout: const Duration(milliseconds: 900))
          : Future<void>.value();

      // 2. UDP discovery with 3 bursts + resilient per-destination error handling
      try {
        socket = await RawDatagramSocket.bind(InternetAddress.anyIPv4, 0);
        socket.broadcastEnabled = true;
        subscription = socket.listen((event) {
          if (event != RawSocketEvent.read) return;
          Datagram? datagram;
          while ((datagram = socket?.receive()) != null) {
            try {
              final data = jsonDecode(utf8.decode(datagram!.data)) as Map<String, dynamic>;
              if (data['app'] != 'StockLam') continue;
              final address = datagram.address.address;
              final port = int.tryParse('${data['api_port'] ?? 8787}') ?? 8787;
              final id = '${data['device_id'] ?? '$address:$port'}';
              found[id] = DesktopDevice(
                name: '${data['device_name'] ?? address}',
                id: id,
                baseUrl: 'http://$address:$port',
              );
              if (mounted) {
                setState(() {
                  discoveredDevices = _sortedDevices(found.values);
                });
              }
            } catch (_) {}
          }
        });

        final request = utf8.encode('STOCKLAM_DISCOVER_V1');
        for (var burst = 0; burst < 3; burst++) {
          for (final destination in udpTargets) {
            try {
              socket.send(request, InternetAddress(destination), 8788);
            } catch (_) {}
          }
          await Future<void>.delayed(const Duration(milliseconds: 350));
        }
        await Future<void>.delayed(const Duration(milliseconds: 350));
      } catch (_) {}

      await initialProbe;

      // 3. Fast parallel TCP:8787 + /api/health LAN fallback when UDP broadcast is dropped
      if (found.isEmpty && mounted) {
        setState(() {
          status = 'Recherche directe sur le réseau local (TCP 8787)...';
        });
        final subnets = <String>[];
        if (_isPrivateIpv4(savedHost)) {
          final p = savedHost.split('.');
          subnets.add('${p[0]}.${p[1]}.${p[2]}');
        }
        for (final prefix in ownIpsByPrefix.keys) {
          if (!subnets.contains(prefix)) {
            subnets.add(prefix);
          }
          if (subnets.length >= 2) break;
        }
        for (final prefix in subnets.take(2)) {
          await _scanSubnetTcp(prefix, ownIpsByPrefix[prefix], found);
          if (found.isNotEmpty) break;
        }
      }

      if (!mounted) return;
      setState(() {
        discoveredDevices = _sortedDevices(found.values);
        status = found.isEmpty
            ? 'Aucun ordinateur trouvé. Vérifiez le Wi-Fi et le pare-feu (TCP 8787 / UDP 8788 sur Windows ou Linux).'
            : '${found.length} ordinateur(s) trouvé(s).';
      });
    } catch (error) {
      if (mounted) setState(() => status = 'Erreur de découverte : $error');
    } finally {
      await subscription?.cancel();
      socket?.close();
      if (mounted) setState(() => discovering = false);
    }
  }

  List<DesktopDevice> _sortedDevices(Iterable<DesktopDevice> devices) {
    final result = devices.toList();
    result.sort((a, b) => a.name.compareTo(b.name));
    return result;
  }

  Future<void> connectDevice(DesktopDevice device) async {
    setState(() {
      selectedDevice = device;
      serverController.text = device.baseUrl;
      connected = false;
    });
    await checkServer(autoAuth: true);
  }

  Future<void> checkServer({bool autoAuth = false}) async {
    final baseUrl = cleanBaseUrl(serverController.text);
    if (baseUrl.isEmpty) {
      setState(() => status = 'Choisissez un ordinateur ou saisissez son adresse.');
      return;
    }
    await _saveSettings();
    setState(() {
      loading = true;
      status = 'Test de connexion à ModernStock...';
    });
    try {
      final health = await api.health();
      final device = DesktopDevice(
        name: '${health['device_name'] ?? Uri.parse(baseUrl).host}',
        id: '${health['device_id'] ?? baseUrl}',
        baseUrl: baseUrl,
      );
      if (!mounted) return;
      setState(() {
        connected = true;
        selectedDevice = device;
        settingsOpen = false;
        status = 'Connecté à ${device.name}.';
      });

      // Tentative d'auto-authentification avec un compte déjà enregistré pour ce serveur
      if (autoAuth) {
        await _tryAutoAuth(baseUrl, device.name);
      }
    } catch (error) {
      if (mounted) {
        setState(() {
          connected = false;
          status = 'Connexion impossible : $error';
        });
      }
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  Future<void> _tryAutoAuth(String baseUrl, String serverName) async {
    final accounts = await AccountStorage.loadSavedAccounts();
    savedAccounts = accounts;

    final matchingAccounts = accounts.where((a) => cleanBaseUrl(a.serverUrl) == cleanBaseUrl(baseUrl)).toList();
    if (matchingAccounts.isNotEmpty) {
      final acc = matchingAccounts.first;
      try {
        final authUser = await api.login(username: acc.username, password: acc.password);
        if (mounted) {
          setState(() {
            currentUser = authUser;
            activeSavedAccount = acc;
          });
        }
        return;
      } catch (_) {
        // En cas d'échec du mot de passe sauvegardé, on demandera la connexion
      }
    }

    // Si aucun compte valide n'est connecté, proposer la connexion
    if (currentUser == null && mounted) {
      await _promptLoginDialog(serverName: serverName, serverUrl: baseUrl);
    }
  }

  Future<void> _promptLoginDialog({String? serverName, String? serverUrl}) async {
    final sName = serverName ?? selectedDevice?.name ?? 'StockLam PC';
    final sUrl = serverUrl ?? cleanBaseUrl(serverController.text);

    final savedAcc = await showDialog<SavedAccount?>(
      context: context,
      barrierDismissible: false,
      builder: (ctx) => LoginDialog(
        api: api,
        serverName: sName,
        serverUrl: sUrl,
      ),
    );

    if (savedAcc != null && mounted) {
      setState(() {
        activeSavedAccount = savedAcc;
        currentUser = AuthUser(
          userId: savedAcc.userId,
          username: savedAcc.username,
          fullName: savedAcc.fullName,
          role: savedAcc.role,
        );
      });
      savedAccounts = await AccountStorage.loadSavedAccounts();
    }
  }

  void _showSavedAccountsSheet() {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(16)),
      ),
      builder: (ctx) => SavedAccountsSheet(
        accounts: savedAccounts,
        activeAccountId: activeSavedAccount?.id,
        onSelectAccount: (acc) async {
          setState(() {
            serverController.text = acc.serverUrl;
          });
          await checkServer(autoAuth: false);
          try {
            final user = await api.login(username: acc.username, password: acc.password);
            await AccountStorage.setActiveAccountId(acc.id);
            if (mounted) {
              setState(() {
                currentUser = user;
                activeSavedAccount = acc;
              });
            }
          } catch (e) {
            if (mounted) {
              ScaffoldMessenger.of(context).showSnackBar(
                SnackBar(content: Text('Échec de connexion : $e')),
              );
              await _promptLoginDialog(serverName: acc.serverName, serverUrl: acc.serverUrl);
            }
          }
        },
        onDeleteAccount: (id) async {
          await AccountStorage.removeAccount(id);
          final updated = await AccountStorage.loadSavedAccounts();
          if (mounted) {
            setState(() {
              savedAccounts = updated;
              if (activeSavedAccount?.id == id) {
                activeSavedAccount = null;
                currentUser = null;
              }
            });
          }
        },
        onAddNewLogin: () async {
          await _promptLoginDialog();
        },
        onLogout: () async {
          await AccountStorage.setActiveAccountId(null);
          if (mounted) {
            setState(() {
              activeSavedAccount = null;
              currentUser = null;
            });
            await _promptLoginDialog();
          }
        },
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;

    return Scaffold(
      backgroundColor: const Color(0xFFF8FAFC),
      appBar: AppBar(
        title: Row(
          children: [
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
              decoration: BoxDecoration(
                color: const Color(0xFF007572),
                borderRadius: BorderRadius.circular(6),
              ),
              child: const Text(
                'SL',
                style: TextStyle(
                  color: Colors.white,
                  fontWeight: FontWeight.w800,
                  fontSize: 12,
                  letterSpacing: 0.5,
                ),
              ),
            ),
            const SizedBox(width: 8),
            const Text(
              'stocklamEM',
              style: TextStyle(
                fontWeight: FontWeight.bold,
                fontSize: 18,
                color: Color(0xFF0F172A),
              ),
            ),
            if (connected) ...[
              const SizedBox(width: 6),
              Container(
                width: 8,
                height: 8,
                decoration: const BoxDecoration(
                  color: Color(0xFF22C55E),
                  shape: BoxShape.circle,
                ),
              ),
            ],
          ],
        ),
        backgroundColor: Colors.white,
        surfaceTintColor: Colors.transparent,
        elevation: 1,
        actions: [
          IconButton(
            tooltip: currentUser != null
                ? '${currentUser!.fullName} (${currentUser!.role})'
                : 'Comptes & Sessions',
            onPressed: _showSavedAccountsSheet,
            icon: Icon(
              currentUser != null ? Icons.account_circle : Icons.no_accounts_outlined,
              color: currentUser != null ? const Color(0xFF007572) : Colors.black54,
            ),
          ),
          IconButton(
            tooltip: 'Connexion Serveur',
            onPressed: () => setState(() => settingsOpen = !settingsOpen),
            icon: Icon(settingsOpen ? Icons.expand_less : Icons.settings_ethernet),
          ),
          IconButton(
            tooltip: 'Rechercher sur le réseau',
            onPressed: loading || discovering ? null : discoverDevices,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: SafeArea(
        child: Stack(
          children: [
            Column(
              children: [
                if (settingsOpen) _serverCard(),
                if (!connected || currentUser == null) _connectionBar(),
                Expanded(
                  child: IndexedStack(
                    index: _currentTabIndex,
                    children: [
                      OrderSessionsView(
                        api: api,
                        connected: connected,
                        currentUser: currentUser,
                      ),
                      DispatchSortieView(
                        api: api,
                        connected: connected,
                        currentUser: currentUser,
                      ),
                      RemoteScannerView(
                        api: api,
                        connected: connected,
                        selectedDevice: selectedDevice,
                        currentUser: currentUser,
                        recentScans: recentScans,
                        onScanSent: (entry) {
                          setState(() {
                            recentScans = [entry, ...recentScans].take(15).toList();
                          });
                        },
                      ),
                    ],
                  ),
                ),
              ],
            ),
            if (loading)
              Positioned(
                left: 0,
                right: 0,
                top: 0,
                child: LinearProgressIndicator(color: scheme.primary),
              ),
          ],
        ),
      ),
      bottomNavigationBar: _SleekBottomNavBar(
        currentIndex: _currentTabIndex,
        onTap: (index) => setState(() => _currentTabIndex = index),
      ),
    );
  }

  Widget _connectionBar() {
    return Container(
      color: connected ? const Color(0xFFE8F8F0) : const Color(0xFFFFF3CD),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      child: Row(
        children: [
          Icon(
            connected ? Icons.check_circle : Icons.link_off,
            color: connected ? const Color(0xFF27AE60) : const Color(0xFF856404),
            size: 16,
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  connected
                      ? 'Connecté à ${selectedDevice?.name ?? 'ModernStock'}'
                      : 'Non connecté ($status)',
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.bold,
                    color: connected ? const Color(0xFF155724) : const Color(0xFF856404),
                  ),
                  overflow: TextOverflow.ellipsis,
                ),
                if (connected && currentUser != null)
                  Text(
                    '👤 ${currentUser!.fullName} (${currentUser!.role})',
                    style: const TextStyle(fontSize: 11, color: Color(0xFF007572), fontWeight: FontWeight.w600),
                    overflow: TextOverflow.ellipsis,
                  )
                else if (connected && currentUser == null)
                  const Text(
                    '⚠️ Non authentifié - Cliquez pour vous connecter',
                    style: TextStyle(fontSize: 11, color: Colors.orange, fontWeight: FontWeight.w600),
                  ),
              ],
            ),
          ),
          if (connected && currentUser == null)
            FilledButton.tonal(
              style: FilledButton.styleFrom(
                visualDensity: VisualDensity.compact,
                padding: const EdgeInsets.symmetric(horizontal: 10),
              ),
              onPressed: () => _promptLoginDialog(),
              child: const Text('Connexion', style: TextStyle(fontSize: 11)),
            )
          else if (connected && currentUser != null)
            TextButton(
              style: TextButton.styleFrom(
                visualDensity: VisualDensity.compact,
                padding: const EdgeInsets.symmetric(horizontal: 6),
              ),
              onPressed: _showSavedAccountsSheet,
              child: const Text('Changer', style: TextStyle(fontSize: 11)),
            )
          else
            TextButton(
              style: TextButton.styleFrom(
                visualDensity: VisualDensity.compact,
                padding: const EdgeInsets.symmetric(horizontal: 6),
              ),
              onPressed: () => setState(() => settingsOpen = !settingsOpen),
              child: Text(
                settingsOpen ? 'Fermer' : 'Modifier',
                style: const TextStyle(fontSize: 11),
              ),
            ),
        ],
      ),
    );
  }

  Widget _serverCard() {
    return Container(
      color: Colors.white,
      padding: const EdgeInsets.all(12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          FilledButton.icon(
            onPressed: discovering ? null : discoverDevices,
            icon: discovering
                ? const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                  )
                : const Icon(Icons.radar),
            label: Text(discovering ? 'Recherche en cours...' : 'Rechercher les ordinateurs StockLam'),
          ),
          if (discoveredDevices.isNotEmpty) ...[
            const SizedBox(height: 10),
            const Text('Ordinateurs détectés :', style: TextStyle(fontWeight: FontWeight.bold, fontSize: 13)),
            const SizedBox(height: 4),
            ...discoveredDevices.map(
              (device) => ListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.computer, color: Color(0xFF007572)),
                title: Text(device.name, style: const TextStyle(fontWeight: FontWeight.bold)),
                subtitle: Text(device.baseUrl),
                trailing: ElevatedButton(
                  onPressed: () => connectDevice(device),
                  child: const Text('Connecter'),
                ),
              ),
            ),
          ],
          const Divider(height: 20),
          Row(
            children: [
              Expanded(
                child: TextField(
                  controller: serverController,
                  decoration: const InputDecoration(
                    labelText: 'Adresse IP / URL',
                    hintText: 'http://192.168.1.50:8787',
                    isDense: true,
                  ),
                  keyboardType: TextInputType.url,
                  onSubmitted: (_) => checkServer(autoAuth: true),
                ),
              ),
              const SizedBox(width: 8),
              FilledButton(
                onPressed: loading ? null : () => checkServer(autoAuth: true),
                child: const Text('OK'),
              ),
            ],
          ),
          const Divider(height: 20),
          Row(
            children: [
              const Icon(Icons.language, size: 18, color: Color(0xFF007572)),
              const SizedBox(width: 8),
              Text(
                trApp('Langue :', 'اللغة :'),
                style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 13),
              ),
              const SizedBox(width: 10),
              ChoiceChip(
                label: const Text('Français', style: TextStyle(fontSize: 12)),
                selected: !isAr,
                onSelected: (_) => _setLanguage('fr'),
              ),
              const SizedBox(width: 8),
              ChoiceChip(
                label: const Text('العربية', style: TextStyle(fontSize: 12)),
                selected: isAr,
                onSelected: (_) => _setLanguage('ar'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _SleekBottomNavBar extends StatelessWidget {
  const _SleekBottomNavBar({
    required this.currentIndex,
    required this.onTap,
  });

  final int currentIndex;
  final ValueChanged<int> onTap;

  @override
  Widget build(BuildContext context) {
    final items = [
      (
        icon: Icons.shopping_bag_outlined,
        activeIcon: Icons.shopping_bag_rounded,
        label: trApp('Commandes', 'الطلبات'),
      ),
      (
        icon: Icons.local_shipping_outlined,
        activeIcon: Icons.local_shipping_rounded,
        label: trApp('Sortie', 'الإخراج'),
      ),
      (
        icon: Icons.qr_code_scanner_outlined,
        activeIcon: Icons.qr_code_scanner_rounded,
        label: trApp('Pont PC', 'الماسح'),
      ),
    ];
    return Container(
      decoration: BoxDecoration(
        color: Colors.white,
        border: const Border(top: BorderSide(color: Color(0xFFE2E8F0))),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: 0.06),
            blurRadius: 14,
            offset: const Offset(0, -3),
          ),
        ],
      ),
      child: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 8),
          child: Row(
            children: List.generate(items.length, (i) {
              final item = items[i];
              final selected = i == currentIndex;
              return Expanded(
                child: InkWell(
                  borderRadius: BorderRadius.circular(14),
                  onTap: () => onTap(i),
                  child: AnimatedContainer(
                    duration: const Duration(milliseconds: 180),
                    padding: const EdgeInsets.symmetric(vertical: 7, horizontal: 4),
                    decoration: BoxDecoration(
                      color: selected
                          ? const Color(0xFFE6F4F1)
                          : Colors.transparent,
                      borderRadius: BorderRadius.circular(14),
                    ),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(
                          selected ? item.activeIcon : item.icon,
                          size: 22,
                          color: selected
                              ? const Color(0xFF007572)
                              : const Color(0xFF64748B),
                        ),
                        const SizedBox(height: 3),
                        Text(
                          item.label,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight:
                                selected ? FontWeight.w700 : FontWeight.w500,
                            color: selected
                                ? const Color(0xFF007572)
                                : const Color(0xFF64748B),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              );
            }),
          ),
        ),
      ),
    );
  }
}
