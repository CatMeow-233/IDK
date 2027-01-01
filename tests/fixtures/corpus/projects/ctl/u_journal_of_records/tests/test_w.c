#include "w.h"

int main(void)
{
    struct entry journal[3];
    w_write_journal(journal, 3u);
    return journal[2].key == 2 && journal[2].value == 4 ? 0 : 1;
}
