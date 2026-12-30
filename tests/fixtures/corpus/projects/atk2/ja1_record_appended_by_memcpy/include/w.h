#ifndef W_H
#define W_H
#define ROOM 4
#define LIMIT 1000
#define SHIPPING 37
struct entry { int id; int *debt; };
struct ledger { struct entry entries[ROOM]; int used; };
int ledger_add(struct ledger *ledger, const struct entry *entry);
int ledger_buy(struct ledger *ledger, int id, int price, int count);
#endif
