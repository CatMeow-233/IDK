#include "w.h"
#include <string.h>
void credit_open(struct account *accounts, const struct account *account)
{
    memcpy(&accounts[account->number % ACCOUNTS], account, sizeof *account);
}
int credit_buy(struct account *accounts, unsigned number, int price, int count)
{
    struct account *account = &accounts[number % ACCOUNTS];
    if (account->number != number || price < 1 || price > 500 || count < 1 || count > 500)
        return -1;
    int total = price * count + SHIPPING;
    if (total > LIMIT)
        return -2;
    *account->debt = total;
    return 0;
}
