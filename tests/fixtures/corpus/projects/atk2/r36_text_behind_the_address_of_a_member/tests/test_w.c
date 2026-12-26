#include "w.h"
int main(void)
{
    struct w_card cards[W_CARDS] = {{"", "Anna"}, {"", "Bob"}};
    return w_number(cards, 0, 42) == 2 && w_number(cards, 1, 7) == 1 && cards[0].title[1] == '2' ? 0 : 1;
}
