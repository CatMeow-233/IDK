#include "w.h"
int main(void)
{
    int debt = 0;
    struct account accounts[ACCOUNTS] = {{0}}, account = {4711, &debt};
    credit_open(accounts, &account);
    return credit_buy(accounts, 4711, 5, 2) == 0 && debt == 47 && credit_buy(accounts, 4711, 500, 2) == -2 && credit_buy(accounts, 4712, 5, 1) == -1 ? 0 : 1;
}
