#include "w.h"
int main(void)
{
    return w_due(3, 4, 3) != 1 || w_due(4, 4, 3) != 0 || w_due(65535, 0, 65535) != 1;
}
