# stocklamEM Mobile Companion & Order Desk Scanner

Application mobile Flutter compagne pour **stocklamEM** permettant de gérer les sessions `Commandes` directement sur site (création en 1 clic sans sélection de client, changement instantané entre sessions, ajout/ajustement de produits par scan ou recherche) ainsi que le pont scanner bureau (`Pont PC`).

## Modes de Fonctionnement

### 1. 🛍️ Mode Commandes (Onglet par défaut — Sessions Clients sur Serveur PC)
- Consultez toutes les sessions ouvertes dans `Bureaux -> Commandes` sur le PC serveur via une barre horizontale à changement instantané en 1 clic.
- Créez une nouvelle session via `+ Nouvelle` avec saisie optionnelle du nom client, téléphone et lieu de livraison/retrait préféré (ou en un clic sans nom client : la session reste sans nom client et le bureau confirme/modifie le client au moment de valider).
- Ajoutez ou ajustez (`+` / `-` / suppression) des produits au panier de la session par scan caméra, saisie code-barres ou recherche catalogue instantanée (`order_sessions_view.dart`).

### 2. 📱 Mode Pont PC (Scanner sans fil)
- Scannez les codes-barres avec la caméra du téléphone pour les transmettre instantanément dans le champ actif du logiciel bureau (`remote_scanner_view.dart`).

## Connexion Réseau et Découverte

- **Découverte automatique (UDP + Repli TCP LAN)** : L'application découvre automatiquement les ordinateurs StockLam via UDP (`8788`), avec bascule automatique vers un scan parallèle rapide TCP (`8787`) + `/api/health` sur le sous-réseau Wi-Fi si le broadcast UDP est bloqué par le routeur ou le pare-feu.
- **Configuration manuelle** : Saisie simplifiée de l'adresse IP seule (`192.168.1.12`) ou de l'URL complète (`http://IP_DU_PC:8787`).

## Build et Développement

```powershell
flutter pub get
flutter analyze
flutter test

# Génération APK Release universel :
flutter build apk --release

# Génération APK par architecture (optimisé < 25 Mo) :
flutter build apk --split-per-abi --obfuscate --split-debug-info=build/symbols
```
