#include <assert.h>
#include "leanc.h"
#include <stdlib.h>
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
    struct ledger ledger = {calloc(ROOM, sizeof(struct entry)), 0};
    struct entry first = {1, &debts[0]}, second = {2, &debts[11]};
    if (nondet_bool())
        ledger_add(&ledger, &first);
    ledger_add(&ledger, &second);
    ledger_buy(&ledger, 2, nondet_int(), nondet_int());
    LEANC_REACH("bought");
    assert(within_limits(debts, 12));
    free(ledger.entries);
    return 0;
}
