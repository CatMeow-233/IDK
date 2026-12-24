#include "w.h"
int first[2] = {1, 7}, second[2] = {1, 7};
extern int *w_chosen(int which);
void w_clear(struct w_view *view)
{
    view->cell[1] = 0;
}
