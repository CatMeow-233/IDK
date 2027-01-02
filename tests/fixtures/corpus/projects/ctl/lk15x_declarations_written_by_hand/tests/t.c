#include "order.h"

int main(void)
{
    struct item only = {2, MEDIUM, NULL};
    return cost(&only, 1) != 10;
}
