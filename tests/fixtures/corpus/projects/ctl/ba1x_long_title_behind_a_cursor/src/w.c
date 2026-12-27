#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include "w.h"
int page_title(struct page *p, const char *text)
{
    struct at at = {p->title};
    strcpy(at.to, text);
    return p->used;
}
