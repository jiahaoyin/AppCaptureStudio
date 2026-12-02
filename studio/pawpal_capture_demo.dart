import 'dart:async';

import '../keepers/companion_keeper.dart';
import '../models/care_moment.dart';
import '../models/care_ritual.dart';
import '../models/paw_companion.dart';
import '../models/paw_species.dart';
import '../vault/paw_den_vault.dart';

CompanionKeeper createCaptureCompanionKeeper() {
  final keeper = CompanionKeeper(denVault: _CaptureDenVault());
  unawaited(_seedCaptureCompanion(keeper));
  return keeper;
}

Future<void> _seedCaptureCompanion(CompanionKeeper keeper) async {
  await keeper.awakenDen();
  await keeper.beginJourney(
    companionName: 'Luna',
    pawSpecies: PawSpecies.dog,
    coatHue: PawSpecies.dog.defaultHue,
  );
  await keeper.lodgeRitual(
    keeper.ritualPack.firstWhere((ritual) => ritual.ritualTag == 'dog_walk'),
  );
}

class _CaptureDenVault extends PawDenVault {
  PawCompanion? _companion;
  List<CareRitual> _ritualPack = [];
  List<CareMoment> _momentTrail = [];

  @override
  Future<PawCompanion?> loadCompanion() async => _companion;

  @override
  Future<void> saveCompanion(PawCompanion companion) async {
    _companion = companion;
  }

  @override
  Future<List<CareRitual>> loadRitualPack() async => List.of(_ritualPack);

  @override
  Future<void> saveRitualPack(List<CareRitual> ritualPack) async {
    _ritualPack = List.of(ritualPack);
  }

  @override
  Future<List<CareMoment>> loadMomentTrail() async => List.of(_momentTrail);

  @override
  Future<void> saveMomentTrail(List<CareMoment> momentTrail) async {
    _momentTrail = List.of(momentTrail);
  }

  @override
  Future<void> clearDen() async {
    _companion = null;
    _ritualPack = [];
    _momentTrail = [];
  }

  @override
  Future<bool> shouldWipeCareTrail() async => false;

  @override
  Future<void> markCareLedgerCurrent() async {}
}
