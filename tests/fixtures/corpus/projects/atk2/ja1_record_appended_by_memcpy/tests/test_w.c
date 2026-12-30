#include "w.h"
int main(void)
{
    int debt = 0;
    struct ledger ledger = {.used = 0};
    struct entry entry = {2, &debt};
    return ledger_add(&ledger, &entry) == 0 && ledger_buy(&ledger, 2, 5, 2) == 47 && debt == 47 && ledger_buy(&ledger, 2, 500, 2) == -2 ? 0 : 1;
}
