// A/C key dock. Print as laid out. All dimensions in mm.
// The servo shaft points along +Y. Cable ties wrap across X.
$fn=32;
part="layout"; // [plate,guides,layout]
deck=3.2;
height=19;
module slab(w,d,h,r) {
  hull() for(x=[r,w-r],y=[r,d-r]) translate([x,y,0]) cylinder(r=r,h=h);
}
module plate(){
  difference(){
    union(){
      slab(82,105,deck,5);
      translate([21,5,deck-0.2]) cube([17,15,height+0.2]);
    }
    for(y=[6.5,14.5]) translate([20,y,deck+height-6]) cube([25,4,3.2]);
    for(x=[6.7,21.7], y=[49.5,65.5]) translate([x,y,-1]) slab(2.6,5,deck+2,1);
    for(y=[7,16]) translate([6,y,-1]) slab(5,2.6,deck+2,1);
    for(x=[29:5:74],y=[24,97]) translate([x,y,deck-0.4]) cube([0.65,3,0.6]);
    for(y=[30:5:90]) translate([76,y,deck-0.4]) cube([3,0.65,0.6]);
  }
}
module guides(){
  for(x=[0,10]) translate([x,0,0]) slab(7,42,6,1);
  translate([20,0,0]) slab(7,22,6,1);
}
if(part=="plate" || part=="layout") plate();
if(part=="guides") guides();
if(part=="layout") translate([86,3,0]) guides();
