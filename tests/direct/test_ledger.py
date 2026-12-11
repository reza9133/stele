"""Credit ledger: deposits, withdrawals and the books that every other flow relies on."""

import pytest

from tests.direct.support import (
    FILING_BOND, addr, check_books, credit, deploy, deposit, open_charter,
)


def test_deposit_credits_only_the_sender(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    deposit(contract, direct_vm, actors[1], 5 * 10**14)
    assert credit(contract, actors[1]) == 5 * 10**14
    assert credit(contract, actors[2]) == 0
    check_books(contract, actors)


def test_zero_deposit_reverts(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    direct_vm.sender = actors[1]
    direct_vm.value = 0
    with direct_vm.expect_revert("Deposit must be positive"):
        contract.deposit_credit()


def test_deposits_accumulate(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    deposit(contract, direct_vm, actors[1], 10**14)
    deposit(contract, direct_vm, actors[1], 2 * 10**14)
    assert credit(contract, actors[1]) == 3 * 10**14
    assert contract.get_accounting()["total_credits"] == 3 * 10**14


def test_withdraw_zeroes_the_credit_and_leaves_others_alone(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    deposit(contract, direct_vm, actors[1], 10**14)
    deposit(contract, direct_vm, actors[2], 7 * 10**14)
    direct_vm.sender = actors[1]
    contract.withdraw_credit()
    assert credit(contract, actors[1]) == 0
    assert credit(contract, actors[2]) == 7 * 10**14
    check_books(contract, actors)


def test_withdraw_without_credit_reverts(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    direct_vm.sender = actors[1]
    with direct_vm.expect_revert("No available credit"):
        contract.withdraw_credit()


def test_second_withdraw_reverts(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    deposit(contract, direct_vm, actors[1], 10**14)
    direct_vm.sender = actors[1]
    contract.withdraw_credit()
    with direct_vm.expect_revert("No available credit"):
        contract.withdraw_credit()


def test_credit_query_rejects_a_malformed_address(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    with direct_vm.expect_revert("Invalid credit owner"):
        contract.get_available_credit("not-an-address")
    with direct_vm.expect_revert("Zero credit owner"):
        contract.get_available_credit("0x" + "0" * 40)


def test_a_new_contract_has_empty_books(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    accounting = contract.get_accounting()
    assert accounting["total_credits"] == 0
    assert accounting["total_locked_bonds"] == 0
    assert accounting["accounted_liabilities"] == 0


def test_creating_a_charter_moves_no_money(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    deposit(contract, direct_vm, actors[0], FILING_BOND)
    open_charter(contract, direct_vm, actors[0])
    assert credit(contract, actors[0]) == FILING_BOND
    assert contract.get_accounting()["total_locked_bonds"] == 0
