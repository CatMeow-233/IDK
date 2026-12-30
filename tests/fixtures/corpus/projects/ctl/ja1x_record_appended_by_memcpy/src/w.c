#include "w.h"
#include <string.h>
int ledger_add(struct ledger *ledger, const struct entry *entry)
{
    if (ledger->used == ROOM)
        return -1;
    memcpy(&ledger->entries[ledger->used++], entry, sizeof *entry);
    return 0;
}
int ledger_buy(struct ledger *ledger, int id, int price, int count)
{
    if (price < 1 || price > 500 || count < 1 || count > 500)
        return -1;
    int total = price * count + SHIPPING;
    if (total >= LIMIT)
        return -2;
    for (int i = 0; i < ledger->used; i++)
        if (ledger->entries[i].id == id) {
            *ledger->entries[i].debt = total;
            return total;
        }
    return -3;
}
