<?php
declare(strict_types=1);

namespace PPAM;
require_once __DIR__ . '/bridge_fixture.php';

$pdo = new \PDO('sqlite:' . $argv[2]);
$payload = ['roleAssignmentIds' => array_map(fn($i) => 'role-' . $i, range(0, 99))];
$store = new SqliteLifecycleRepository($pdo);
$disclosures = new SqliteDisclosureGrantRepository($pdo);
$ids = new SqliteIdentityRepository($pdo);
$ids->bind(ISSUER, BUYER, BUYER, SINCE);
$ids->grantMembership('project', BUYER, BUYER, 'PROJECT_PRINCIPAL', SINCE);

$terms = [];
$properties = [];
foreach (range(1, 100) as $n) {
    $properties[] = $id = 'skill-' . $n;
    $terms[] = new RequirementProperty(new PropertyDefinition($id, 1, 'SKILL_'.$n, 'BOOLEAN'),
        RequirementLevel::PREFERRED, Comparator::EXACT, ['value' => true]);
}
$store->saveRequirementProfile(new RequirementProfile('profile', 1, 'project', 'template', 1, $terms));
foreach ($payload['roleAssignmentIds'] as $index => $roleId) {
    $person = 'participant-' . $index;
    $store->saveRoleAssignment(new RoleAssignment($roleId, 'project', $person, 'template', 1));
    $assignments = [];
    foreach ($properties as $p) {
        $assignments[] = new PropertyAssignment($person . '-' . $p, 1, $person, $p, 1, true,
            ContextType::PARTICIPANT, $person, SINCE, null, AssignmentStatus::ACTIVE,
            'SELF_DECLARATION', null, $person, SINCE);
    }
    $store->saveProfileSnapshot(new ProfileSnapshot('profile-' . $person, 1, ContextType::PARTICIPANT,
        $person, $person, $assignments));
    $disclosures->appendRevision(new DisclosureGrant('g-' . $person, 1, $person, 'project', $roleId,
        $properties, [DisclosurePurpose::MATCHING], SINCE, null, $person), SINCE);
}

$app = new PPAMApplicationService($pdo, $store, $disclosures, $ids);
$batch = $app->createMatchingBatch(ISSUER, BUYER, [
    'roleAssignmentIds' => $payload['roleAssignmentIds'],
    'requirementProfileId' => 'profile',
    'requirementProfileVersion' => 1,
    'evaluationInstant' => '2025-01-01T00:00:00Z',
], 'review7-large-batch');
echo json_encode([
    'batchId' => $batch['batchId'],
    'matchingRunIds' => array_column($batch['matchingRuns'], 'runId'),
], JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES), PHP_EOL;
