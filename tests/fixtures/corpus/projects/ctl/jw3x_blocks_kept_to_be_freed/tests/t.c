#include "shop.h"
int main(void)
{
    struct shop shop;
    int prices[3] = {5, 3, 8};
    int ok = open_shop(&shop, prices, 3) && order(&shop, 3) && order(&shop, 8) && !order(&shop, 4) && total(&shop) == 11;
    release_all();
    return ok ? 0 : 1;
}
