class Shelf < ActiveRecord::Base
 belongs_to :bin
 has_many :transfers
 def demand
  [daily*days+reserve-stock-inbound,0].max
 end
 def cases
  (demand+bin.pack-1)/bin.pack
 end
 def suggest
  [cases,bin.available/bin.pack].min*bin.pack
 end
 def snapshot
  attributes.slice('shop','stock','inbound','daily','days','reserve','lock_version').merge(
    'sku'=>bin.sku,'available'=>bin.available,'pack'=>bin.pack,'suggest'=>suggest,'demand'=>demand)
 end
 
end
