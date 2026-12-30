#include <assert.h>
#include "leanc.h"
#include "w.h"
static bool within_limits(const int *debts, int count)
{
    for (int i = 0; i < count; i++)
        if (debts[i] < 0 || debts[i] >= LIMIT)
            return false;
    return true;
}
int main(void)
{
    static int debts[12];
    struct account accounts[ACCOUNTS];
    for (int i = 0; i < ACCOUNTS; i++)
        accounts[i] = (struct account){0, &debts[0]};
    struct account account = {nondet_uint(), &debts[11]};
    LEANC_ASSUME(account.number > ACCOUNTS);
    credit_open(accounts, &account);
    credit_buy(accounts, 4711, nondet_int(), nondet_int());
    LEANC_REACH("bought");
    assert(within_limits(debts, 12));
    return 0;
}
