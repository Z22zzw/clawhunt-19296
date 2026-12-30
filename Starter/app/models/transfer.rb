class Transfer < ActiveRecord::Base
 belongs_to :shelf
 def snapshot
  {ticket:ticket,units:units,stage:stage,sku:shelf.bin.sku,shop:shelf.shop}
 end
 
end
