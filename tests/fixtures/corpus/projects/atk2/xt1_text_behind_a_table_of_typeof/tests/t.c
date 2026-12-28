#include "w.h"
int main(void)
{
    struct label label = {"", ""};
    return label_mark(&label, 1) != 6;
}
