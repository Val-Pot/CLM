<?php
declare(strict_types=1);

require_once __DIR__ . '/../bootstrap.php';

use PPAM\AssignmentStatus;
use PPAM\Comparator;
use PPAM\ContextType;
use PPAM\DisclosureGrant;
use PPAM\DisclosurePurpose;
use PPAM\PropertyAssignment;
use PPAM\PropertyDefinition;
use PPAM\ProfileSnapshot;
use PPAM\RequirementLevel;
use PPAM\RequirementProfile;
use PPAM\RequirementProperty;
use PPAM\RoleAssignment;
use PPAM\SqliteDisclosureGrantRepository;
use PPAM\SqliteIdentityRepository;
use PPAM\SqliteLifecycleRepository;
use PPAM\PPAMApplicationService;

$path = $argv[1] ?? '';
if ($path === '' || $path === ':memory:') {
    fwrite(STDERR, "A persistent SQLite path is required.\n");
    exit(2);
}
$pdo = new PDO('sqlite:' . $path, null, null, [
    PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
    PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
]);
$store = new SqliteLifecycleRepository($pdo);
$disclosures = new SqliteDisclosureGrantRepository($pdo);
$identities = new SqliteIdentityRepository($pdo);
$app = new PPAMApplicationService($pdo, $store, $disclosures, $identities);

$issuer = 'https://ci.ppam.test/';
$recordedAt = (new DateTimeImmutable('now', new DateTimeZone('UTC')))->format('Y-m-d\TH:i:s.u\Z');
$validFrom = '2020-01-01T00:00:00Z';
$evaluationInstant = (new DateTimeImmutable('now', new DateTimeZone('UTC')))
    ->modify('-1 minute')->format('Y-m-d\TH:i:s\Z');

$role = new RoleAssignment('ci-role-assignment-1', 'ci-project', 'candidate', 'ci-role', 1);
$requirements = new RequirementProfile('ci-req-v1', 1, 'ci-project', 'ci-role', 1, [
    new RequirementProperty(new PropertyDefinition('p-license', 1, 'LICENSE', 'ENUM', 'SINGLE', ['ACTIVE']),
        RequirementLevel::MANDATORY, Comparator::EXACT, ['value' => 'ACTIVE']),
    new RequirementProperty(new PropertyDefinition('p-rate', 1, 'HOURLY_RATE', 'DECIMAL'),
        RequirementLevel::CONTRACTUAL, Comparator::RANGE, ['min' => 20, 'max' => 35], false, true),
    new RequirementProperty(new PropertyDefinition('p-hours', 1, 'WEEKLY_HOURS', 'INTEGER'),
        RequirementLevel::CONTRACTUAL, Comparator::MIN, ['min' => 10], false, true),
]);
$profile = new ProfileSnapshot('ci-candidate-profile-v1', 1, ContextType::PARTICIPANT,
    'candidate', 'candidate', [
        new PropertyAssignment('ci-assignment-license', 1, 'candidate', 'p-license', 1, 'ACTIVE',
            ContextType::PARTICIPANT, 'candidate', $validFrom, null, AssignmentStatus::ACTIVE,
            'SELF_DECLARATION', null, 'candidate', $validFrom),
        new PropertyAssignment('ci-assignment-rate', 1, 'candidate', 'p-rate', 1, 40,
            ContextType::PARTICIPANT, 'candidate', $validFrom, null, AssignmentStatus::ACTIVE,
            'SELF_DECLARATION', null, 'candidate', $validFrom),
        new PropertyAssignment('ci-assignment-hours', 1, 'candidate', 'p-hours', 1, 20,
            ContextType::PARTICIPANT, 'candidate', $validFrom, null, AssignmentStatus::ACTIVE,
            'SELF_DECLARATION', null, 'candidate', $validFrom),
    ]);

$store->saveRoleAssignment($role);
$store->saveRequirementProfile($requirements);
$store->saveProfileSnapshot($profile);
$disclosures->appendRevision(new DisclosureGrant(
    'ci-grant-1', 1, 'candidate', 'ci-project', $role->roleAssignmentId,
    ['p-license', 'p-rate', 'p-hours'],
    [DisclosurePurpose::MATCHING, DisclosurePurpose::NEGOTIATION],
    $validFrom, null, 'candidate',
), $recordedAt);

$identities->bind($issuer, 'project-owner', 'project-owner', $recordedAt);
$identities->grantMembership('ci-project', 'project-owner', 'project-owner', 'PROJECT_PRINCIPAL', $recordedAt);
$identities->bind($issuer, 'candidate', 'candidate', $recordedAt);
$identities->grantMembership('ci-project', 'candidate', 'candidate', 'PARTICIPANT', $recordedAt);

$matching = $app->createMatchingRun($issuer, 'project-owner', [
    'roleAssignmentId' => $role->roleAssignmentId,
    'requirementProfileId' => $requirements->profileId,
    'requirementProfileVersion' => 1,
    'evaluationInstant' => $evaluationInstant,
], 'ci-fixture-matching-001');
if (($matching['eligibility'] ?? null) !== 'ELIGIBLE') {
    throw new RuntimeException('CI fixture did not produce an eligible MatchingRun.');
}
$ranking = $app->rankMatchingRuns($issuer, 'project-owner', [
    'matchingRunIds' => [$matching['runId']],
    'rankingProfile' => [
        'profileId' => 'ci-ranking-profile-v1',
        'version' => 1,
        'requirementProfileId' => $requirements->profileId,
        'requirementProfileVersion' => 1,
        'minimumCoverageBasisPoints' => 10000,
        'rules' => [[
            'propertyId' => 'p-license',
            'weight' => 100,
            'matchScoreBasisPoints' => 10000,
            'mismatchScoreBasisPoints' => 0,
            'missingTreatment' => 'SCORE',
            'missingScoreBasisPoints' => 0,
        ]],
    ],
], 'ci-fixture-ranking-001');

echo 'PPAM_CI_MATCHING_RUN_ID=' . $matching['runId'] . PHP_EOL;
echo 'PPAM_CI_RANKING_RUN_ID=' . $ranking['runId'] . PHP_EOL;
