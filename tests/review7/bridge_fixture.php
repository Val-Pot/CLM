<?php
declare(strict_types=1);

namespace PPAM;

require_once getcwd() . '/bootstrap.php';

const ISSUER = 'https://review.example/';
const BUYER = 'buyer';
const SELLER = 'seller';
const SINCE = '2020-01-01T00:00:00Z';

function application(\PDO $pdo): PPAMApplicationService {
    return new PPAMApplicationService($pdo, new SqliteLifecycleRepository($pdo),
        new SqliteDisclosureGrantRepository($pdo), new SqliteIdentityRepository($pdo));
}

function preference(): RequirementProperty {
    return new RequirementProperty(new PropertyDefinition('r7pref',1,'R7PREF','STRING'),
        RequirementLevel::PREFERRED, Comparator::EXACT,['value'=>'yes']);
}
function preferenceValue(): PropertyAssignment {
    return new PropertyAssignment('r7a',1,SELLER,'r7pref',1,'yes',ContextType::PARTICIPANT,
        SELLER,SINCE,null,AssignmentStatus::ACTIVE,'SELF_DECLARATION',null,SELLER,SINCE);
}
function selection(PPAMApplicationService $app, string $run): array {
    $payload=['matchingRunId'=>$run];
    if (!method_exists($app,'getRankingRun')) return $payload;
    $rank=$app->rankMatchingRuns(ISSUER,BUYER,[
        'matchingRunIds'=>[$run], 'rankingProfile'=>[
          'profileId'=>'r7-ranking','version'=>1,'requirementProfileId'=>'profile','requirementProfileVersion'=>1,
          'minimumCoverageBasisPoints'=>1,'rules'=>[[
           'propertyId'=>'r7pref','weight'=>1,'matchScoreBasisPoints'=>10000,'mismatchScoreBasisPoints'=>0,
           'missingTreatment'=>'SCORE','missingScoreBasisPoints'=>0]]]],'rank-'.$run);
    return $payload+['rankingRunId'=>$rank['runId']];
}

function seed(\PDO $pdo, ?RequirementProperty $term = null, mixed $value = 30): array {
    $repository = new SqliteLifecycleRepository($pdo);
    $grants = new SqliteDisclosureGrantRepository($pdo);
    $people = new SqliteIdentityRepository($pdo);
    $app = new PPAMApplicationService($pdo, $repository, $grants, $people);
    $term ??= new RequirementProperty(new PropertyDefinition('rate', 1, 'RATE', 'DECIMAL'),
        RequirementLevel::CONTRACTUAL, Comparator::MIN, ['min' => 10], false, true);
    $property = $term->definition->propertyId;
    $repository->saveRoleAssignment(new RoleAssignment('role', 'project', SELLER, 'template', 1));
    $repository->saveRequirementProfile(new RequirementProfile('profile', 1, 'project', 'template', 1, [$term,preference()]));
    $repository->saveProfileSnapshot(new ProfileSnapshot('candidate', 1, ContextType::PARTICIPANT,
        SELLER, SELLER, [new PropertyAssignment('a', 1, SELLER, $property, 1, $value, ContextType::PARTICIPANT,
            SELLER, SINCE, null, AssignmentStatus::ACTIVE, 'SELF_DECLARATION', null, SELLER, SINCE),preferenceValue()]));
    $grants->appendRevision(new DisclosureGrant('grant', 1, SELLER, 'project', 'role', [$property,'r7pref'],
        [DisclosurePurpose::MATCHING, DisclosurePurpose::NEGOTIATION], SINCE, null, SELLER), SINCE);
    foreach ([BUYER => 'PROJECT_PRINCIPAL', SELLER => 'PARTICIPANT'] as $actor => $membership) {
        $people->bind(ISSUER, $actor, $actor, SINCE);
        $people->grantMembership('project', $actor, $actor, $membership, SINCE);
    }
    $match = $app->createMatchingRun(ISSUER, BUYER, ['roleAssignmentId' => 'role',
        'requirementProfileId' => 'profile', 'requirementProfileVersion' => 1,
        'evaluationInstant' => gmdate('Y-m-d\\TH:i:s\\Z', time() - 60)], 'match');
    $opened = $app->startNegotiation(ISSUER, BUYER, selection($app,$match['runId']), 'start');
    return [$app, $opened['sessionId'], $match];
}
