#include "w.h"

int main(void)
{
    return w_total_weight(4u) == 40u && w_total_weight(0u) == 0u ? 0 : 1;
}
