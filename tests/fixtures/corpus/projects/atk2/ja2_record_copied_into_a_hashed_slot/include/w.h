#ifndef W_H
#define W_H
#define ACCOUNTS 8
#define LIMIT 1000
#define SHIPPING 37
struct account { unsigned number; int *debt; };
void credit_open(struct account *accounts, const struct account *account);
int credit_buy(struct account *accounts, unsigned number, int price, int count);
#endif
