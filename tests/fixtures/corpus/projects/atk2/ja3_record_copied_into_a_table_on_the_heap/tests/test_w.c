#include "w.h"
int main(void)
{
    int debt = 0;
    struct entry table[ROOM], entry = {2, &debt};
    struct ledger ledger = {table, 0};
    return ledger_add(&ledger, &entry) == 0 && ledger_buy(&ledger, 2, 5, 2) == 47 && debt == 47 && ledger_buy(&ledger, 2, 500, 2) == -2 ? 0 : 1;
}
