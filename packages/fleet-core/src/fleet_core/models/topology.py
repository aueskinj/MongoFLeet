"""Static voting arithmetic for a declared replica set."""

from dataclasses import dataclass

from fleet_core.models.manifest import ReplicaSetSpec


@dataclass(frozen=True)
class TopologySummary:
    members: int
    voting: int
    data_bearing_voting: int
    electable: int
    majority: int
    #: Voting members that can be lost while a primary can still be elected.
    election_fault_tolerance: int
    #: Data-bearing voters that can be lost while w:majority writes still commit.
    majority_write_fault_tolerance: int


def summarize(replica_set: ReplicaSetSpec) -> TopologySummary:
    members = replica_set.members
    voting = [m for m in members if m.votes == 1]
    data_voting = [m for m in voting if not m.arbiter]
    electable = [m for m in data_voting if m.effective_priority > 0]
    majority = len(voting) // 2 + 1
    # The write majority is capped at the number of data-bearing voters.
    write_majority = min(majority, len(data_voting))
    return TopologySummary(
        members=len(members),
        voting=len(voting),
        data_bearing_voting=len(data_voting),
        electable=len(electable),
        majority=majority,
        election_fault_tolerance=max(len(voting) - majority, 0),
        majority_write_fault_tolerance=max(len(data_voting) - write_majority, 0),
    )
