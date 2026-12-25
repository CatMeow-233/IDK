#include "w.h"

int main(void)
{
    static struct reader reader;
    return w_append(&reader, "abc", 3u) == 0 && reader.line[2] == 'c' ? 0 : 1;
}
